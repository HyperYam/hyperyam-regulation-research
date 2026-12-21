"""HyperYam Regulation - Beispielclient (oeffentlich). Nur Python-Standardbibliothek.

Der Client sendet NUR Zahlen (Messwerte) und empfaengt Entscheidungen. Er
benoetigt keine Modell-API-Schluessel und sendet keine Prompts oder
Gespraechsinhalte. Die Entscheidungen werden im EIGENEN Agentensystem
ausgefuehrt; die Zuordnung zu konkreten Stellgroessen liegt beim Entwickler.

Hinweis: EXPERIMENTELL. Die Wirksamkeit an realen LLM-Flotten ist nicht belegt.
"""
import json
import time
import urllib.error
import urllib.request


class ApiError(Exception):
    def __init__(self, status, code, body=None):
        super().__init__(f"{status} {code}")
        self.status, self.code, self.body = status, code, body or {}


class LeaseTracker:
    """Haelt gesperrte Verbindungen LOKAL mit Ablaufrunde (Lease).

    Eine Sperre laeuft von selbst aus, auch wenn der Server nicht mehr antwortet.
    """

    def __init__(self):
        self.blocks = {}          # (agent, link) -> release_at_tick

    def apply(self, decisions):
        if not decisions:
            return
        for b in decisions.get("active_blocks", []):
            self.blocks[(b["agent"], b["link"])] = b["release_at_tick"]
        for b in decisions.get("new_blocks", []):
            self.blocks[(b["agent"], b["link"])] = b["release_at_tick"]
        for r in decisions.get("releases", []):
            self.blocks.pop((r["agent"], r["link"]), None)

    def is_blocked(self, agent, link, tick):
        until = self.blocks.get((agent, link))
        if until is None:
            return False
        if tick >= until:
            del self.blocks[(agent, link)]
            return False
        return True

    def release_all(self):
        self.blocks.clear()


class HyperYamClient:
    def __init__(self, base_url, token, timeout=10.0, retries=2):
        self.base, self.token = base_url.rstrip("/"), token
        self.timeout, self.retries = timeout, retries
        self.leases = LeaseTracker()
        self.session_id = None
        self.n_agents = None
        self.agents = None
        self.next_tick = 0
        self.server_ok = True

    # -------------------------------------------------------------- transport
    def _call(self, method, path, body=None, raw=False):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.base + path, data=data, method=method)
        req.add_header("Authorization", "Bearer " + self.token)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                payload = r.read()
                return payload.decode() if raw else json.loads(payload)
        except urllib.error.HTTPError as e:
            try:
                err = json.loads(e.read())["error"]
            except Exception:
                err = {"code": "unknown"}
            raise ApiError(e.code, err.get("code", "unknown"), err)

    # -------------------------------------------------------------------- API
    def create_session(self, agents, in_links, thr_source, load_nominal,
                       load_runaway_ref, run_id="run1", arm="unlabeled",
                       measurement_source_id=None):
        """thr_source="independent" erfordert eine measurement_source_id (Kennung Ihrer
        dokumentierten, unabhaengigen Messquelle). Der Regulationsmodus ist zusaetzlich
        nur nach Freigabe durch den Betreiber verfuegbar; ohne Freigabe: Beobachtung."""
        body = dict(agents=agents, in_links=in_links, thr_source=thr_source,
                    load_nominal=load_nominal, load_runaway_ref=load_runaway_ref,
                    run_id=run_id, arm=arm)
        if measurement_source_id is not None:
            body["measurement_source_id"] = measurement_source_id
        r = self._call("POST", "/v1/sessions", body)
        self.session_id, self.agents, self.n_agents = r["session_id"], agents, len(agents)
        self.regulation_available = bool(r.get("regulation_permitted"))
        self._deg = [len(in_links.get(a, [])) for a in agents]
        return r

    def set_run(self, run_id, arm=None):
        body = {"run_id": run_id}
        if arm:
            body["arm"] = arm
        return self._call("POST", f"/v1/sessions/{self.session_id}/run", body)

    def enable_regulation(self):
        return self._call("POST", f"/v1/sessions/{self.session_id}/mode",
                          {"mode": "regulation", "confirm": True})

    def observation_mode(self):
        r = self._call("POST", f"/v1/sessions/{self.session_id}/mode", {"mode": "observation"})
        self.leases.release_all()
        return r

    def abort(self):
        """Manueller Abbruch: lokale Sperren sofort freigeben, Server nach Moeglichkeit informieren."""
        self.leases.release_all()
        try:
            return self._call("POST", f"/v1/sessions/{self.session_id}/abort")
        except (urllib.error.URLError, OSError, ApiError):
            return None

    def export(self, run_id=None):
        q = f"?run_id={run_id}" if run_id else ""
        return self._call("GET", f"/v1/sessions/{self.session_id}/export{q}", raw=True)

    def delete_session(self):
        return self._call("DELETE", f"/v1/sessions/{self.session_id}")

    # ----------------------------------------------------------------- frames
    def empty_frame(self, tick):
        n = self.n_agents
        return dict(tick=tick, thr=[None] * n, rep=[None] * n, load=[None] * n,
                    sim=[[None] * d for d in self._deg])

    def send_frame(self, frame):
        """Sendet einen Messrahmen (idempotent wiederholbar). Rueckgabe: Antwort oder None.

        Bei Netz-/Serverausfall: KEINE neue Sperre, bestehende Sperren laufen lokal aus.
        """
        attempt, caught_up = 0, False
        while True:
            try:
                resp = self._call("POST", f"/v1/sessions/{self.session_id}/frames", frame)
                self.server_ok = True
                self.next_tick = resp["tick"] + 1
                if resp.get("release_all"):        # z. B. Freigabe widerrufen: alles oeffnen
                    self.leases.release_all()
                self.leases.apply(resp.get("decisions"))
                return resp
            except ApiError as e:
                if e.code == "tick_gap" and not caught_up:   # verpasste Runden als Leerrunden nachmelden
                    caught_up = True
                    for t in range(e.body.get("expected_tick", frame["tick"]), frame["tick"]):
                        self._call("POST", f"/v1/sessions/{self.session_id}/frames",
                                   self.empty_frame(t))
                    continue
                raise
            except (urllib.error.URLError, OSError, TimeoutError):
                self.server_ok = False
                if attempt >= self.retries:
                    return None
                time.sleep(min(0.2 * 2 ** attempt, 2.0))
                attempt += 1

    def blocked(self, agent, link, tick):
        """Fuer das eigene Agentensystem: ist die Eingangsverbindung in dieser Runde gesperrt?"""
        return self.leases.is_blocked(agent, link, tick)
