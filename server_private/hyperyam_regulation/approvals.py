"""Betreiberseitige Freigabe des Regulationsmodus.

Der Server kann die Unabhaengigkeit einer Messquelle NICHT automatisch pruefen.
Die Kontrolle ist deshalb organisatorisch: Der Betreiber prueft einen dokumentierten
Nachweis ausserhalb dieses Systems und traegt die Freigabe hier ein
(Nutzer + Messquellen-Kennung + Verweis auf den Nachweis). Ohne eingetragene, gueltige
Freigabe bleibt der Beobachtungsmodus die einzige Moeglichkeit. Eine Freigabe kann
jederzeit widerrufen werden und wirkt dann sofort auf laufende Sitzungen.

Fail-closed: fehlende, unlesbare oder fehlerhafte Datei = keine Freigaben.
"""
from __future__ import annotations

import datetime as dt
import fcntl
import json
import logging
import os
import re
import secrets
import threading

log = logging.getLogger("hyperyam")
ID_RE = re.compile(r"^[A-Za-z0-9_.:\-]{1,64}$")
REF_RE = re.compile(r"^[A-Za-z0-9_.:/\- ]{1,200}$")


def _now():
    return dt.datetime.now(dt.timezone.utc)


def _iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


class ApprovalStore:
    """Lesender Zugriff des Servers (mit automatischem Neuladen bei Dateiaenderung)."""

    def __init__(self, path):
        self.path = path
        self._key = None
        self._records = []
        self.error = False
        self._lock = threading.Lock()

    def _load(self):
        try:
            st = os.stat(self.path)
            key = (st.st_mtime_ns, st.st_size)
        except OSError:
            key = None
        with self._lock:
            if key == self._key and key is not None:
                return
            self._key = key
            self._records, self.error = [], False
            if key is None:
                return                                   # keine Datei = keine Freigaben
            try:
                with open(self.path, encoding="utf-8") as f:
                    data = json.load(f)
                recs = data["approvals"]
                assert isinstance(recs, list) and all(isinstance(r, dict) for r in recs)
                self._records = recs
            except Exception:
                self._records, self.error = [], True      # fail-closed
                log.error("approvals file unreadable: no approvals active")

    def check(self, user, source_id, now=None):
        """-> (ok, approval_id oder None). Nur ein Treffer mit status=approved und
        gueltigem Zeitraum zaehlt."""
        self._load()
        now = now or _now()
        for r in self._records:
            if (r.get("user") == user and r.get("measurement_source_id") == source_id
                    and r.get("status") == "approved"):
                vu = r.get("valid_until")
                if vu:
                    try:
                        end = dt.datetime.strptime(vu, "%Y-%m-%d").replace(
                            tzinfo=dt.timezone.utc) + dt.timedelta(days=1)
                    except ValueError:
                        continue                          # unlesbares Datum = ungueltig
                    if now >= end:
                        continue
                return True, r.get("approval_id")
        return False, None


# ----------------------------------------------------------- Betreiberwerkzeug
def _audit(path, rec):
    with open(path + ".audit.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, separators=(",", ":")) + "\n")


def _locked_update(path, fn):
    with open(path + ".lock", "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        data = {"approvals": []}
        if os.path.exists(path):
            data = json.load(open(path, encoding="utf-8"))
        out = fn(data)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
        return out


def grant(path, user, source_id, evidence_ref, operator, valid_until=None, notes=""):
    """Traegt eine Freigabe ein. evidence_ref verweist auf den dokumentierten Nachweis
    (z. B. Aktenzeichen); das Werkzeug kann dessen Inhalt nicht pruefen."""
    for v in (user, source_id, operator):
        if not ID_RE.match(v or ""):
            raise ValueError("invalid identifier")
    if not REF_RE.match(evidence_ref or ""):
        raise ValueError("evidence_ref required")
    if valid_until:
        dt.datetime.strptime(valid_until, "%Y-%m-%d")
    rec = dict(approval_id="ap-" + secrets.token_hex(6), user=user,
               measurement_source_id=source_id, evidence_ref=evidence_ref,
               approved_by=operator, approved_at=_iso(_now()), valid_until=valid_until,
               status="approved", notes=notes[:500])

    def fn(data):
        data["approvals"].append(rec)
        return rec
    _locked_update(path, fn)
    _audit(path, dict(action="grant", **{k: rec[k] for k in (
        "approval_id", "user", "measurement_source_id", "evidence_ref", "valid_until")},
        operator=operator, at=rec["approved_at"]))
    return rec


def revoke(path, approval_id, operator, reason):
    if not ID_RE.match(operator or "") or not reason:
        raise ValueError("operator and reason required")

    def fn(data):
        for r in data["approvals"]:
            if r.get("approval_id") == approval_id and r.get("status") == "approved":
                r.update(status="revoked", revoked_by=operator, revoked_at=_iso(_now()),
                         revoke_reason=reason[:500])
                return True
        return False
    ok = _locked_update(path, fn)
    if ok:
        _audit(path, dict(action="revoke", approval_id=approval_id, operator=operator,
                          reason=reason[:500], at=_iso(_now())))
    return ok


def list_approvals(path):
    if not os.path.exists(path):
        return []
    return json.load(open(path, encoding="utf-8"))["approvals"]
