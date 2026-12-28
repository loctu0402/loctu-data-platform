import argparse
import os
import sys
from datetime import date, datetime, timezone

from gspread.auth import READONLY_SCOPES
from landing import write_snapshot
from sources import open_ops_book

COLUMNS = {
    "monthly_targets": ("month", "kitchen_id", "platform", "target_orders", "target_net_revenue"),
    "trailing_4w_rating": ("week_start", "kitchen_id", "rated_deliveries", "avg_rating"),
}


class SheetShapeError(Exception):
    pass


def rows(book):
    tabs = {}
    for tab, columns in COLUMNS.items():
        header, *values = book.worksheet(tab).get_all_values()
        for column in columns:
            if column not in header:
                raise SheetShapeError(f"tab {tab} lacks column {column}")
        if "" in header:
            raise SheetShapeError(f"tab {tab} has a blank header cell")
        if not values:
            raise SheetShapeError(f"tab {tab} lacks a data row")
        tabs[tab] = [dict(zip(header, row)) for row in values]
    return tabs


def main(argv=None):
    parser = argparse.ArgumentParser(description="Snapshot the two ops sheet tabs for an as-of date into the landing folder.")
    parser.add_argument("--as-of", type=date.fromisoformat, required=True)
    parser.add_argument("--root", default=os.environ.get("PLATFORM_LANDING_ROOT"))
    parser.add_argument("--refetch", action="store_true")
    args = parser.parse_args(argv)
    if not args.root:
        parser.error("pass --root or set PLATFORM_LANDING_ROOT")
    try:
        for tab, values in rows(open_ops_book(os.environ["PLATFORM_OPS_SHEET_ID"], READONLY_SCOPES)).items():
            feed = f"ops_{tab}"
            path = write_snapshot(args.root, feed, args.as_of, values, "ops sheet", datetime.now(timezone.utc), args.refetch)
            print(f"{feed}: {f'wrote {path}' if path else f'already has a snapshot for {args.as_of}'}")
    except SheetShapeError as error:
        print(error)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
