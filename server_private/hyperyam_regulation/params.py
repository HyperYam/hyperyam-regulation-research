"""Referenzparametersatz. Wird ausschliesslich aus dem unveraenderten
Original ``out4_best.json`` (Schluessel ``lecha2``) geladen und gegen den
festgeschriebenen SHA-256 geprueft. Kein Parameter ist von aussen einstellbar.

Die Parameter wurden nur in der Simulation abgestimmt und sind NICHT fuer reale
LLM-Flotten validiert.
"""
import hashlib
import json
import os

from .core import PARAM_KEYS

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_ORIGINALS = os.path.normpath(os.path.join(HERE, "..", "..", "originals"))

PINNED = {
    "python_regulation_v2/parameter/out4_best.json":
        "d4cc0d5b4cbdeb835c29daa39f4dc4ce820332fadb5d122b1ae2dd5e715a1d1e",
    "python_regulation_v2/replikation/lecha_regulation_v2_original_unmodified.py":
        "84ec0f10c43eca8633b75f6b4143092e1e58c0e40569a1fd2d254f2cab9b3d5a",
}


def verify_originals(originals_dir=DEFAULT_ORIGINALS):
    for rel, sha in PINNED.items():
        p = os.path.join(originals_dir, rel)
        with open(p, "rb") as f:
            if hashlib.sha256(f.read()).hexdigest() != sha:
                raise RuntimeError("integrity check failed")


def load_reference_params(originals_dir=DEFAULT_ORIGINALS):
    verify_originals(originals_dir)
    with open(os.path.join(originals_dir, "python_regulation_v2/parameter/out4_best.json")) as f:
        j = json.load(f)["lecha2"]
    P = {k: j[k] for k in PARAM_KEYS}
    # Der im Referenzsatz deaktivierte Mechanismus (Diversitaet oben) bleibt deaktiviert.
    if P["gain_div"] != 0.0:
        raise RuntimeError("integrity check failed")
    return P
