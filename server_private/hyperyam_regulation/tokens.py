"""Token-Verwaltung. Es werden nur SHA-256-Hashes gespeichert."""
import hashlib
import hmac
import json
import os
import re
import secrets

USER_RE = re.compile(r"^[A-Za-z0-9_.\-]{1,64}$")


def add_user(path, user):
    """Legt ein Token an, gibt es EINMAL zurueck und speichert nur den Hash."""
    if not USER_RE.match(user):
        raise ValueError("user")
    data = {"users": {}}
    if os.path.exists(path):
        data = json.load(open(path))
    token = "hy_" + secrets.token_urlsafe(32)
    data["users"][user] = {"sha256": hashlib.sha256(token.encode()).hexdigest()}
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=1)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)
    return token


def load_users(path):
    data = json.load(open(path))
    return {u: v["sha256"] for u, v in data["users"].items()}


def authenticate(users, header):
    """Rueckgabe: Nutzer-ID oder None. Konstantzeit-Vergleich ueber alle Eintraege."""
    if not header or not header.startswith("Bearer ") or len(header) > 200:
        return None
    h = hashlib.sha256(header[7:].strip().encode()).hexdigest()
    found = None
    for u, sha in users.items():
        if hmac.compare_digest(sha, h):
            found = u
    return found
