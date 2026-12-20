"""GPU cloud price tracker. See README.md."""
from __future__ import annotations

import argparse
import subprocess
import sys
import time

import pandas as pd

from tracker import build_report, price_database, scrapers


def watch(hours: float) -> None:
    while True:
        print(f"--- {price_database.utcnow()}", flush=True)
        for cmd in ("collect", "report"):  # subprocesses, so one crash does not end the loop
            subprocess.run([sys.executable, __file__, cmd])
        time.sleep(hours * 3600)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect", help="fetch today's prices and save them")
    c.add_argument("--only", nargs="*", choices=list(scrapers.REGISTRY))
    c.add_argument("--dry-run", action="store_true", help="print, do not save")
    sub.add_parser("report", help="rebuild report/report.html and print the main tables")
    sub.add_parser("history", help="report plus day-by-day price history, as report_history.html")
    w = sub.add_parser("watch", help="collect and report on a loop")
    w.add_argument("--hours", type=float, default=24)
    args = ap.parse_args(argv)

    if args.cmd == "watch":
        if args.hours < 1:
            ap.error("--hours must be at least 1, to stay polite to the sites")
        watch(args.hours)
    elif args.cmd == "collect":
        rows, status = scrapers.run_all(price_database.utcnow(), args.only)
        for name, result in status.items():
            print(f"  {name:12s} {result}")
        if args.dry_run:
            print(pd.DataFrame(rows).to_string() if rows else "(no rows)")
        else:
            print(f"inserted {price_database.insert_rows(rows)} new rows")
    else:
        res = build_report.build(history=args.cmd == "history")
        print(res["current"].round(2).to_string(index=False))
        print()
        print(res["breakeven"].round(1).to_string(index=False))
        print(f"\nFull report: {res['page']}")


if __name__ == "__main__":
    main()
