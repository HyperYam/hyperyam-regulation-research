#!/usr/bin/env python3
"""Startet die API. Aufruf: python3 run_server.py --config config.json"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hyperyam_regulation.api import main  # noqa: E402

if __name__ == "__main__":
    main()
