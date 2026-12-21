#!/usr/bin/env python3
"""Betreiberwerkzeug: Freigabe des Regulationsmodus.

  grant   --file approvals.json --operator NAME --user U --source SOURCE_ID --evidence-ref REF
          [--valid-until YYYY-MM-DD] [--notes TEXT]
  revoke  --file approvals.json --operator NAME --approval-id ap-... --reason TEXT
  list    --file approvals.json

WICHTIG: Dieses Werkzeug prueft den Nachweis NICHT. Es dokumentiert nur, dass der Betreiber
einen Nachweis geprueft und freigegeben hat (siehe docs_private/OPERATOR_APPROVAL_PROCEDURE.md).
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hyperyam_regulation import approvals as A  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("grant")
    g.add_argument("--file", required=True); g.add_argument("--operator", required=True)
    g.add_argument("--user", required=True); g.add_argument("--source", required=True)
    g.add_argument("--evidence-ref", required=True); g.add_argument("--valid-until")
    g.add_argument("--notes", default="")
    r = sub.add_parser("revoke")
    r.add_argument("--file", required=True); r.add_argument("--operator", required=True)
    r.add_argument("--approval-id", required=True); r.add_argument("--reason", required=True)
    l = sub.add_parser("list")
    l.add_argument("--file", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "grant":
        rec = A.grant(a.file, a.user, a.source, a.evidence_ref, a.operator, a.valid_until, a.notes)
        print(json.dumps(rec, indent=1))
    elif a.cmd == "revoke":
        ok = A.revoke(a.file, a.approval_id, a.operator, a.reason)
        print("revoked" if ok else "not found / not active")
        return 0 if ok else 1
    else:
        for rec in A.list_approvals(a.file):
            print(json.dumps(rec))
    return 0


if __name__ == "__main__":
    sys.exit(main())
