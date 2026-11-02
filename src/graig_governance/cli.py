"""Command line: graig-gov {demo,metrics,verify,sweep}."""

from __future__ import annotations

import argparse
import sys

from . import demo
from .engine import Governor
from .metrics import render


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="graig-gov", description="Governance layer for autonomous LLM agents."
    )
    parser.add_argument("--db", default="governance.db", help="SQLite file (default: %(default)s)")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("demo", help="run a scripted scenario in memory and print the results")
    sub.add_parser("metrics", help="print the governance dashboard")
    sub.add_parser("verify", help="check the ledger's hash chain")
    sub.add_parser("sweep", help="escalate and expire overdue approvals")
    args = parser.parse_args(argv)

    if args.command == "demo":
        print(demo.run())
        return 0

    gov = Governor(args.db)
    try:
        if args.command == "metrics":
            print(render(gov.metrics()))
        elif args.command == "verify":
            v = gov.ledger.verify()
            if not v.ok:
                print(f"BROKEN at entry {v.first_bad_seq}", file=sys.stderr)
                return 1
            print(f"ok: {v.entries} entries, head {v.head}")
        elif args.command == "sweep":
            s = gov.approvals.sweep()
            print(f"escalated {list(s.escalated)}, expired {list(s.expired)}")
    finally:
        gov.close()
    return 0
