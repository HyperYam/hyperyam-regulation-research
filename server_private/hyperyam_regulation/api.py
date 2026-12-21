"""Geschuetzte HTTP-API, nur Standardbibliothek + numpy.

Lokale Einrichtung und Start siehe README.md im Release-Stammverzeichnis.
Der Server bindet standardmaessig nur an 127.0.0.1.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from .approvals import ApprovalStore
from .demo import Demo
from .session import ApiError, SessionManager, ERRORS
from .tokens import authenticate, load_users

DEFAULT_CONFIG = dict(
    host="127.0.0.1", port=8480, data_dir="./data", tokens_file="./tokens.json", approvals_file="./approvals.json",
    originals_dir=None, max_body_bytes=262_144, rate_per_s=20.0, rate_burst=40,
    demo_rate_per_s=0.2, demo_rate_burst=3, failed_auth_per_min=10,
    max_inflight=32, socket_timeout_s=10, limits={},
)
SID_RE = re.compile(r"^[A-Za-z0-9_\-]{10,40}$")
log = logging.getLogger("hyperyam")


class Bucket:
    def __init__(self, rate, burst):
        self.rate, self.burst, self.d, self.lock = rate, burst, {}, threading.Lock()

    def allow(self, key, cost=1.0):
        now = time.monotonic()
        with self.lock:
            if len(self.d) > 10000:
                self.d = {k: v for k, v in self.d.items() if now - v[1] < 120}
            tok, ts = self.d.get(key, (self.burst, now))
            tok = min(self.burst, tok + (now - ts) * self.rate)
            ok = tok >= cost
            self.d[key] = (tok - cost if ok else tok, now)
            return ok


def _reject_const(c):
    raise ValueError("bad constant")


class Handler(BaseHTTPRequestHandler):
    server_version = "HyperYamAPI"
    sys_version = ""
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):            # keine Standard-Zugriffsprotokolle mit Details
        pass

    # ----------------------------------------------------------------- output
    def _send(self, status, obj, ctype="application/json", raw=None):
        body = raw if raw is not None else json.dumps(obj, separators=(",", ":")).encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _err(self, code, extra=None):
        self.close_connection = True      # evtl. ungelesenen Rumpf nicht weiterverwenden
        st, msg = ERRORS[code]
        self._send(st, {"error": {"code": code, "message": msg, **(extra or {})}})

    def _json_body(self):
        n = self.headers.get("Content-Length")
        if n is None or not n.isdigit():
            raise ApiError("invalid_request")
        n = int(n)
        if n > self.server.cfg["max_body_bytes"]:
            raise ApiError("too_large")
        raw = self.rfile.read(n)
        try:
            return json.loads(raw.decode("utf-8"), parse_constant=_reject_const)
        except Exception:
            raise ApiError("invalid_request")

    # ---------------------------------------------------------------- routing
    def _dispatch(self, method):
        srv = self.server
        if not srv.inflight.acquire(blocking=False):
            return self._err("busy")
        try:
            ip = self.client_address[0]
            u = urlparse(self.path)
            parts = [p for p in u.path.split("/") if p]
            if parts == ["v1", "health"] and method == "GET":
                return self._send(200, {"status": "ok"})
            if not srv.ip_bucket.allow(ip, 0.2):
                return self._err("rate_limited")
            user = authenticate(srv.users, self.headers.get("Authorization"))
            if user is None:
                if not srv.fail_bucket.allow(ip):
                    return self._err("rate_limited")
                return self._err("unauthorized")
            if not srv.user_bucket.allow(user):
                return self._err("rate_limited")
            return self._route(method, user, parts, parse_qs(u.query))
        except ApiError as e:
            return self._err(e.code, e.extra)
        except Exception:
            log.exception("internal error")
            return self._err("internal")
        finally:
            srv.inflight.release()

    def _route(self, method, user, parts, q):
        srv, mgr = self.server, self.server.mgr
        if len(parts) < 2 or parts[0] != "v1":
            raise ApiError("not_found")
        if parts[1] == "demo":
            return self._demo(method, user, parts, q)
        if parts[1] != "sessions":
            raise ApiError("not_found")
        if len(parts) == 2 and method == "POST":
            s = mgr.create(user, self._json_body())
            return self._send(201, s.info())
        if len(parts) < 3 or not SID_RE.match(parts[2]):
            raise ApiError("not_found")
        s = mgr.get(user, parts[2])
        sub = parts[3] if len(parts) > 3 else None
        if len(parts) > 4:
            raise ApiError("not_found")
        if sub is None and method == "GET":
            return self._send(200, s.info())
        if sub is None and method == "DELETE":
            mgr.delete(user, parts[2])
            return self._send(200, {"deleted": True})
        if sub == "frames" and method == "POST":
            return self._send(200, s.process_frame(self._json_body()))
        if sub == "mode" and method == "POST":
            return self._send(200, s.set_mode(self._json_body()))
        if sub == "run" and method == "POST":
            return self._send(200, s.set_run(self._json_body()))
        if sub == "abort" and method == "POST":
            return self._send(200, s.abort())
        if sub == "export" and method == "GET":
            rid = q.get("run_id", [None])[0]
            data = "".join(s.export_lines(rid)).encode()
            return self._send(200, None, "application/x-ndjson", raw=data)
        raise ApiError("not_found")

    def _demo(self, method, user, parts, q):
        srv = self.server
        if srv.demo is None:
            raise ApiError("not_found")
        if parts[2:] == ["options"] and method == "GET":
            return self._send(200, srv.demo.options())
        if parts[2:] == ["run"] and method == "POST":
            body = self._json_body()
            if not isinstance(body, dict) or set(body) - {"scenario", "seeds", "methods"}:
                raise ApiError("invalid_request")
            if not srv.demo_bucket.allow(user):
                raise ApiError("rate_limited")
            if not srv.demo.sem.acquire(blocking=False):
                raise ApiError("busy")
            try:
                try:
                    res = srv.demo.run(body.get("scenario"), body.get("seeds"),
                                       body.get("methods"))
                except ValueError:
                    raise ApiError("invalid_request")
            finally:
                srv.demo.sem.release()
            return self._send(200, res)
        raise ApiError("not_found")

    def do_GET(self): self._dispatch("GET")
    def do_POST(self): self._dispatch("POST")
    def do_DELETE(self): self._dispatch("DELETE")
    def do_PUT(self): self._err("not_found")
    do_PATCH = do_PUT
    do_OPTIONS = do_PUT

    def setup(self):
        super().setup()
        self.connection.settimeout(self.server.cfg["socket_timeout_s"])


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64

    def __init__(self, cfg):
        c = dict(DEFAULT_CONFIG, **cfg)
        self.cfg = c
        os.makedirs(c["data_dir"], exist_ok=True)
        self.users = load_users(c["tokens_file"])
        self.approvals = ApprovalStore(c["approvals_file"])
        self.mgr = SessionManager(c["data_dir"], c["limits"], c["originals_dir"],
                                  self.approvals)
        kw = {"originals_dir": c["originals_dir"]} if c["originals_dir"] else {}
        self.demo = Demo(**kw)
        self.inflight = threading.BoundedSemaphore(c["max_inflight"])
        self.user_bucket = Bucket(c["rate_per_s"], c["rate_burst"])
        self.ip_bucket = Bucket(c["rate_per_s"] * 5, c["rate_burst"] * 5)
        self.fail_bucket = Bucket(c["failed_auth_per_min"] / 60.0, c["failed_auth_per_min"])
        self.demo_bucket = Bucket(c["demo_rate_per_s"], c["demo_rate_burst"])
        super().__init__((c["host"], c["port"]), Handler)


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    a = ap.parse_args(argv)
    cfg = json.load(open(a.config))
    logging.basicConfig(filename=os.path.join(cfg.get("data_dir", "."), "server.log"),
                        level=logging.INFO)
    srv = Server(cfg)
    print("listening on", srv.server_address)
    srv.serve_forever()


if __name__ == "__main__":
    main()
