#!/usr/bin/env python3
"""Legt einen Nutzer-Token an (Ausgabe EINMALIG; gespeichert wird nur der SHA-256-Hash).
Aufruf: python3 manage_tokens.py <tokens.json> <user_id>
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hyperyam_regulation.tokens import add_user  # noqa: E402

if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    print(add_user(sys.argv[1], sys.argv[2]))
