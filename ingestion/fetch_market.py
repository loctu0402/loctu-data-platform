import argparse
import os
import sys
from datetime import date, datetime, timezone

import holidays
import requests

from landing import read_snapshot, write_snapshot

SOURCE = {"holidays": "https://holidays.readthedocs.io/en/latest/"}


def holiday_rows(as_of, get=requests.get):
    days = holidays.country_holidays("VN", years=(as_of.year, as_of.year + 1), language="en_US")
    return [{"holiday_date": str(day), "holiday_name": name} for day, name in sorted(days.items())]


FEEDS = {"holidays": holiday_rows}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Snapshot public feeds for an as-of date into the landing folder.")
    parser.add_argument("--feed", action="append", choices=[*FEEDS, "all"], required=True)
    parser.add_argument("--as-of", type=date.fromisoformat, required=True)
    parser.add_argument("--root", default=os.environ.get("PLATFORM_LANDING_ROOT"))
    parser.add_argument("--refetch", action="store_true")
    args = parser.parse_args(argv)
    if not args.root:
        parser.error("pass --root or set PLATFORM_LANDING_ROOT")
    failed = False
    for name in FEEDS if "all" in args.feed else args.feed:
        try:
            if read_snapshot(args.root, name, args.as_of) and not args.refetch:
                print(f"{name}: already has a snapshot for {args.as_of}")
                continue
            rows = FEEDS[name](args.as_of)
            path = write_snapshot(args.root, name, args.as_of, rows, SOURCE[name], datetime.now(timezone.utc), args.refetch)
            print(f"{name}: wrote {path}")
        except Exception as error:
            print(f"feed {name} failed: {error}")
            failed = True
    return 3 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
