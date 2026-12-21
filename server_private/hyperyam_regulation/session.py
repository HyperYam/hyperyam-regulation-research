"""Sitzungsschicht: Validierung, Modi, Laeufe, Zustandsverwaltung.

Jede Sitzung gehoert genau einem Nutzer und hat einen eigenen Reglerzustand.
Fehlerantworten kommen aus einem festen Katalog und nennen keine internen
Parameter, Algorithmen oder Architekturdetails.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import secrets
import threading
import time

import numpy as np

from . import CONTRACT_VERSION
from .core import Regulator
from .params import load_reference_params

EMIT_SIM = 3.0          # interne Skala der Last (nicht oeffentlich dokumentiert)
ID_RE = re.compile(r"^[A-Za-z0-9_.:\-]{1,64}$")
TAG_RE = re.compile(r"^[A-Za-z0-9_.:\- ]{1,64}$")
THR_SOURCES = ("independent", "unspecified")

NOTICE = ("Experimental. Parameters were tuned only in a simulation and are NOT "
          "validated for real LLM fleets. No claim of effectiveness.")

DEFAULT_LIMITS = dict(
    max_agents=1000, max_links_per_agent=16, max_sessions_per_user=5,
    max_sessions_total=200, session_idle_ttl_s=3600, session_log_bytes=50_000_000,
    min_valid_fraction=0.5,
)

ERRORS = {
    "invalid_request": (400, "The request is not valid."),
    "invalid_frame": (400, "The measurement frame is not valid."),
    "unauthorized": (401, "Authentication required."),
    "not_found": (404, "Not found."),
    "late_frame": (409, "The frame refers to an earlier round."),
    "tick_gap": (409, "The frame skips rounds; send empty rounds for missed rounds."),
    "conflicting_duplicate": (409, "A different frame was already accepted for this round."),
    "regulation_not_permitted": (409, "Regulation mode is not permitted for this session."),
    "regulation_not_approved": (409, "Regulation mode requires operator approval, which is not in place."),
    "confirmation_required": (409, "Explicit confirmation is required."),
    "limit_exceeded": (429, "A resource limit was reached."),
    "too_large": (413, "The request is too large."),
    "log_full": (507, "The run record of this session is full; start a new session."),
    "rate_limited": (429, "Too many requests."),
    "busy": (503, "The service is busy; retry later."),
    "internal": (500, "Internal error."),
}


class ApiError(Exception):
    def __init__(self, code, extra=None):
        self.code = code
        self.status = ERRORS[code][0]
        self.message = ERRORS[code][1]
        self.extra = extra or {}
        super().__init__(code)


def _num(v, lo, hi, allow_null=True):
    if v is None:
        if allow_null:
            return float("nan")
        raise ApiError("invalid_frame")
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ApiError("invalid_frame")
    f = float(v)
    if not math.isfinite(f) or f < lo or f > hi:
        raise ApiError("invalid_frame")
    return f


def _only_keys(d, allowed, required=()):
    if not isinstance(d, dict):
        raise ApiError("invalid_request")
    if set(d) - set(allowed) or any(k not in d for k in required):
        raise ApiError("invalid_request")


class Session:
    def __init__(self, sid, owner, spec, limits, data_dir, params, approvals=None):
        self.sid, self.owner, self.limits = sid, owner, limits
        self.approvals = approvals
        self.lock = threading.RLock()
        self.created = self.touched = time.time()
        L = limits
        _only_keys(spec, ("agents", "in_links", "thr_source", "load_nominal",
                          "load_runaway_ref", "run_id", "arm", "measurement_source_id"),
                   ("agents", "thr_source", "load_nominal", "load_runaway_ref"))
        agents = spec["agents"]
        if (not isinstance(agents, list) or not 1 <= len(agents) <= L["max_agents"]
                or any(not isinstance(a, str) or not ID_RE.match(a) for a in agents)
                or len(set(agents)) != len(agents)):
            raise ApiError("invalid_request")
        links = spec.get("in_links", {})
        if not isinstance(links, dict) or set(links) - set(agents):
            raise ApiError("invalid_request")
        if spec["thr_source"] not in THR_SOURCES:
            raise ApiError("invalid_request")
        try:
            nom = _num(spec["load_nominal"], 0.0, 1e12, False)
            ref = _num(spec["load_runaway_ref"], 0.0, 1e12, False)
        except ApiError:
            raise ApiError("invalid_request")
        if not ref > nom:
            raise ApiError("invalid_request")
        idx = {a: i for i, a in enumerate(agents)}
        rows = []
        for a in agents:
            r = links.get(a, [])
            if (not isinstance(r, list) or len(r) > L["max_links_per_agent"]
                    or any(not isinstance(x, str) or x not in idx or x == a for x in r)):
                raise ApiError("invalid_request")
            rows.append([idx[x] for x in r])
        self.agents, self.N = list(agents), len(agents)
        self.deg = [len(r) for r in rows]
        self.K = max(1, max(self.deg))
        self.nb = np.zeros((self.N, self.K), int)
        self.exists = np.zeros((self.N, self.K), bool)
        for i, r in enumerate(rows):
            self.nb[i, :len(r)] = r
            self.exists[i, :len(r)] = True
        self.thr_source = spec["thr_source"]
        src = spec.get("measurement_source_id")
        if self.thr_source == "independent":
            if not isinstance(src, str) or not ID_RE.match(src):
                raise ApiError("invalid_request")
        elif src is not None:
            raise ApiError("invalid_request")
        self.source_id = src
        self.nom, self.ref = nom, ref
        self.run_id = self._tag(spec.get("run_id", "run1"))
        self.arm = self._tag(spec.get("arm", "unlabeled"))
        self.mode = "observation"
        self.params = params
        self.reg = None
        self.last_tick = None
        self.last_digest = None
        self.last_response = None
        self.log_bytes = 0
        os.makedirs(os.path.join(data_dir, "sessions"), exist_ok=True)
        self.log_path = os.path.join(data_dir, "sessions", sid + ".jsonl")
        self.frames_total = 0
        self.aborts = 0
        self._log(dict(event="session_created", n_agents=self.N, links=int(self.exists.sum()),
                       thr_source=self.thr_source, measurement_source_id=self.source_id,
                       contract=CONTRACT_VERSION))

    @staticmethod
    def _tag(v):
        if not isinstance(v, str) or not TAG_RE.match(v):
            raise ApiError("invalid_request")
        return v

    # ---------------------------------------------------------------- logging
    def _log(self, rec):
        rec = dict(rec, t_wall=round(time.time(), 3), run_id=self.run_id,
                   arm=self.arm, mode=getattr(self, "mode", "observation"))
        line = json.dumps(rec, separators=(",", ":")) + "\n"
        with open(self.log_path, "a", encoding="utf-8") as f:
            f.write(line)
        self.log_bytes += len(line)

    # ------------------------------------------------------------------- info
    def approval_state(self):
        """'not_applicable' (keine unabhaengige Quelle deklariert) | 'approved' | 'not_approved'."""
        if self.thr_source != "independent":
            return "not_applicable", None
        ok, aid = (self.approvals.check(self.owner, self.source_id)
                   if self.approvals is not None else (False, None))
        return ("approved" if ok else "not_approved"), aid

    def info(self):
        state, _ = self.approval_state()
        return dict(session_id=self.sid, mode=self.mode, run_id=self.run_id,
                    arm=self.arm, n_agents=self.N, n_links=int(self.exists.sum()),
                    thr_source=self.thr_source, last_tick=self.last_tick,
                    regulation_permitted=state == "approved",
                    regulation_approval=state,
                    contract_version=CONTRACT_VERSION, notice=NOTICE)

    # ------------------------------------------------------------------ modes
    def set_run(self, body):
        _only_keys(body, ("run_id", "arm"), ("run_id",))
        with self.lock:
            self.run_id = self._tag(body["run_id"])
            if "arm" in body:
                self.arm = self._tag(body["arm"])
            self._log(dict(event="run_set"))
            return self.info()

    def set_mode(self, body):
        _only_keys(body, ("mode", "confirm"), ("mode",))
        with self.lock:
            if body["mode"] == "observation":
                return self._to_observation(abort=False)
            if body["mode"] != "regulation":
                raise ApiError("invalid_request")
            if self.thr_source != "independent":
                raise ApiError("regulation_not_permitted")
            state, aid = self.approval_state()
            if state != "approved":
                raise ApiError("regulation_not_approved")
            if body.get("confirm") is not True:
                raise ApiError("confirmation_required")
            if self.mode != "regulation":
                self.reg = Regulator(self.params, self.N, self.K)
                self.mode = "regulation"
                self._log(dict(event="mode_regulation", after_tick=self.last_tick,
                               approval_id=aid))
            return self.info()

    def abort(self):
        with self.lock:
            return self._to_observation(abort=True)

    def _to_observation(self, abort, event=None):
        released = self._blocks_list() if self.reg is not None else []
        was = self.mode
        self.mode, self.reg = "observation", None
        if abort:
            self.aborts += 1
        self._log(dict(event=event or ("abort" if abort else "mode_observation"),
                       released=len(released), previous=was, after_tick=self.last_tick))
        out = self.info()
        out["release_all"] = True
        out["released_links"] = released
        out["aborted"] = bool(abort)
        return out

    def _blocks_list(self, ecl=None):
        e = self.reg.ecl if ecl is None else ecl
        out = []
        for i, k in zip(*np.nonzero((e > 0) & self.exists)):
            out.append(dict(agent=self.agents[i], link=int(k),
                            source=self.agents[self.nb[i, k]],
                            release_at_tick=None if self.last_tick is None
                            else int(self.last_tick + e[i, k] + 1)))
        return out

    # ----------------------------------------------------------------- frames
    def _parse_frame(self, fr):
        _only_keys(fr, ("tick", "thr", "rep", "load", "sim", "link_valid"),
                   ("tick", "thr", "rep", "load"))
        tick = fr["tick"]
        if isinstance(tick, bool) or not isinstance(tick, int) or not 0 <= tick < 2**31:
            raise ApiError("invalid_frame")
        N = self.N
        arrs = {}
        for name, hi in (("thr", 1.0), ("rep", 1.0), ("load", 1e12)):
            v = fr[name]
            if not isinstance(v, list) or len(v) != N:
                raise ApiError("invalid_frame")
            arrs[name] = np.array([_num(x, 0.0, hi) for x in v])
        sim = np.full((N, self.K), np.nan)
        sv = fr.get("sim")
        if sv is not None:
            if not isinstance(sv, list) or len(sv) != N:
                raise ApiError("invalid_frame")
            for i, row in enumerate(sv):
                if not isinstance(row, list) or len(row) != self.deg[i]:
                    raise ApiError("invalid_frame")
                for k, x in enumerate(row):
                    sim[i, k] = _num(x, -1.0 - 1e-9, 1.0 + 1e-9)   # Rundungsspielraum
        lvalid = np.ones((N, self.K), bool)
        lv = fr.get("link_valid")
        if lv is not None:
            if not isinstance(lv, list) or len(lv) != N:
                raise ApiError("invalid_frame")
            for i, row in enumerate(lv):
                if (not isinstance(row, list) or len(row) != self.deg[i]
                        or any(not isinstance(x, bool) for x in row)):
                    raise ApiError("invalid_frame")
                for k, x in enumerate(row):
                    lvalid[i, k] = x
        return tick, arrs["thr"], arrs["rep"], arrs["load"], sim, lvalid

    @staticmethod
    def _digest(tick, thr, rep, load, sim, lvalid):
        h = hashlib.sha256(str(tick).encode())
        for a in (thr, rep, load, sim, lvalid):
            h.update(np.ascontiguousarray(a).tobytes())
        return h.hexdigest()

    def process_frame(self, fr):
        tick, thr, rep, load, sim, lvalid = self._parse_frame(fr)   # Fehler: kein Zustand geaendert
        dig = self._digest(tick, thr, rep, load, sim, lvalid)
        with self.lock:
            if self.last_tick is not None:
                if tick == self.last_tick:
                    if dig == self.last_digest:
                        r = dict(self.last_response)
                        r["replayed"] = True
                        return r
                    raise ApiError("conflicting_duplicate")
                if tick < self.last_tick:
                    raise ApiError("late_frame", {"expected_tick": self.last_tick + 1})
                if tick > self.last_tick + 1:
                    raise ApiError("tick_gap", {"expected_tick": self.last_tick + 1})
            if self.log_bytes > self.limits["session_log_bytes"]:
                raise ApiError("log_full")
            # Freigabe zurueckgezogen/abgelaufen -> sofort Beobachtungsmodus, alles freigeben
            withdrawn = None
            if self.mode == "regulation" and self.approval_state()[0] != "approved":
                withdrawn = self._to_observation(abort=False, event="approval_withdrawn")

            v_thr = np.isfinite(thr)
            v_rep = np.isfinite(rep)
            v_load = np.isfinite(load)
            link_ok = lvalid & self.exists        # dynamisch gueltige gerichtete Verbindungen
            v_sim = np.isfinite(sim) & link_ok
            v_node_disc = v_thr & v_rep
            n_edges = int(self.exists.sum())
            n_links_ok = int(link_ok.sum())
            v_evid = (v_node_disc & v_load)[self.nb] & link_ok
            frac_thr = float(v_thr.mean())
            frac_evid = float(v_evid.sum() / n_links_ok) if n_links_ok else 1.0
            degraded = (frac_thr < self.limits["min_valid_fraction"]
                        or frac_evid < self.limits["min_valid_fraction"])
            resp = dict(contract_version=CONTRACT_VERSION, tick=tick, mode=self.mode,
                        run_id=self.run_id, arm=self.arm, replayed=False,
                        validated_for_real_fleets=False, notice=NOTICE,
                        degraded=bool(degraded) if self.mode == "regulation" else False,
                        valid_fractions=dict(thr=round(frac_thr, 4),
                                             evidence=round(frac_evid, 4),
                                             links=round(n_links_ok / n_edges, 4)
                                             if n_edges else 1.0),
                        decisions=None)
            if withdrawn is not None:
                resp.update(approval_withdrawn=True, release_all=True,
                            released_links=withdrawn["released_links"])
            snap = None
            if self.mode == "regulation":
                snap = (self.reg.ecl.copy(), self.reg.ecnt.copy(), self.reg.sp.copy(),
                        self.reg.tick)
                try:
                    resp["decisions"] = self._decide(tick, thr, rep, load, sim, v_thr,
                                                     v_node_disc, v_evid, v_sim, degraded)
                except Exception:
                    self.reg.ecl, self.reg.ecnt, self.reg.sp, self.reg.tick = snap
                    raise
            try:
                self._log(dict(event="frame", tick=tick, degraded=resp["degraded"],
                               invalid_links=[[self.agents[i], int(k)] for i, k in
                                              zip(*np.nonzero(self.exists & ~lvalid))],
                               thr=[None if np.isnan(x) else x for x in thr],
                               rep=[None if np.isnan(x) else x for x in rep],
                               load=[None if np.isnan(x) else x for x in load],
                               sim=[[None if np.isnan(sim[i, k]) else sim[i, k]
                                     for k in range(self.deg[i])] for i in range(self.N)],
                               decisions=self._compact(resp["decisions"])))
            except Exception:
                if snap is not None:
                    self.reg.ecl, self.reg.ecnt, self.reg.sp, self.reg.tick = snap
                raise
            self.last_tick, self.last_digest, self.last_response = tick, dig, resp
            self.frames_total += 1
            self.touched = time.time()
            return resp

    def _compact(self, d):
        """Protokoll-Kurzform: nur Eintraege, die vom Neutralwert abweichen."""
        if d is None:
            return None
        nz = lambda arr, neutral: {str(i): v for i, v in enumerate(arr) if v != neutral}
        return dict(applies_from_tick=d["applies_from_tick"], new_blocks=d["new_blocks"],
                    releases=d["releases"], n_active_blocks=len(d["active_blocks"]),
                    explore_add=nz(d["explore_add"], 0.0),
                    imitation_factor=nz(d["imitation_factor"], 1.0),
                    diversity_push=nz(d["diversity_push"], 0.0))

    def _decide(self, tick, thr, rep, load, sim, v_thr, v_node_disc, v_evid, v_sim,
                degraded):
        thr0 = np.where(v_thr, thr, 0.0)
        disc_node = np.where(v_node_disc, rep, 0.0) - np.where(v_node_disc, thr, 0.0)
        emit_node = EMIT_SIM * np.maximum(0.0, np.where(np.isfinite(load), load, 0.0)
                                          - self.nom) / (self.ref - self.nom)
        ecl_before = self.reg.ecl.copy()
        out = self.reg.step(tick, thr0, disc_node[self.nb], emit_node[self.nb],
                            np.where(v_sim, sim, 0.0), self.exists, v_thr=v_thr,
                            v_evid=v_evid, v_sim=v_sim, degraded=degraded)
        ecl = self.reg.ecl
        new_blocks = [dict(agent=self.agents[i], link=int(k),
                           source=self.agents[self.nb[i, k]], release_at_tick=out["release_at"])
                      for i, k in zip(*np.nonzero(out["close"]))]
        released = [dict(agent=self.agents[i], link=int(k), source=self.agents[self.nb[i, k]])
                    for i, k in zip(*np.nonzero((ecl_before > 0) & (ecl <= 0) & self.exists))]
        active = []
        for i, k in zip(*np.nonzero((ecl > 0) & self.exists)):
            active.append(dict(agent=self.agents[i], link=int(k),
                               source=self.agents[self.nb[i, k]],
                               release_at_tick=int(tick + ecl[i, k] + 1)))
        return dict(applies_from_tick=tick + 1,
                    new_blocks=new_blocks, releases=released, active_blocks=active,
                    explore_add=[float(x) for x in out["explore_add"]],
                    imitation_factor=[float(x) for x in out["imitation_factor"]],
                    diversity_push=[float(x) for x in out["diversity_push"]])

    def export_lines(self, run_id=None):
        with self.lock:
            with open(self.log_path, encoding="utf-8") as f:
                for line in f:
                    if run_id is None or json.loads(line).get("run_id") == run_id:
                        yield line

    def destroy(self):
        with self.lock:
            try:
                os.remove(self.log_path)
            except OSError:
                pass


class SessionManager:
    def __init__(self, data_dir, limits=None, originals_dir=None, approvals=None):
        self.data_dir = data_dir
        self.approvals = approvals
        self.limits = dict(DEFAULT_LIMITS, **(limits or {}))
        self.params = (load_reference_params(originals_dir) if originals_dir
                       else load_reference_params())
        self.sessions = {}
        self.lock = threading.Lock()

    def _expire(self):
        now = time.time()
        for sid in [s for s, x in self.sessions.items()
                    if now - x.touched > self.limits["session_idle_ttl_s"]]:
            self.sessions.pop(sid).destroy()

    def create(self, owner, spec):
        with self.lock:
            self._expire()
            mine = sum(1 for s in self.sessions.values() if s.owner == owner)
            if (mine >= self.limits["max_sessions_per_user"]
                    or len(self.sessions) >= self.limits["max_sessions_total"]):
                raise ApiError("limit_exceeded")
            sid = secrets.token_urlsafe(16)
            s = Session(sid, owner, spec, self.limits, self.data_dir, self.params,
                        self.approvals)
            self.sessions[sid] = s
            return s

    def get(self, owner, sid):
        with self.lock:
            self._expire()
            s = self.sessions.get(sid)
        if s is None or s.owner != owner:       # fremde Sitzung == nicht vorhanden
            raise ApiError("not_found")
        s.touched = time.time()
        return s

    def delete(self, owner, sid):
        s = self.get(owner, sid)
        with self.lock:
            self.sessions.pop(sid, None)
        s.destroy()
