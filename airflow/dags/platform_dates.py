import argparse
import sys
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

LOCAL = ZoneInfo("Asia/Ho_Chi_Minh")


def local_time(logical_date):
    if logical_date is None:
        raise ValueError("this run has no logical date; trigger it with one so the as-of is known")
    return logical_date.astimezone(LOCAL)


def as_of_for(logical_date):
    return local_time(logical_date).date() - timedelta(days=1)


def as_of_today(logical_date):
    return local_time(logical_date).date()


def until_for(logical_date):
    return (local_time(logical_date) + timedelta(minutes=15)).strftime("%H:%M")


def logical_dates(first, last):
    return [datetime.combine(first + timedelta(days=n + 1), time(0, 30), LOCAL).isoformat() for n in range((last - first).days + 1)]


def main(argv=None):
    parser = argparse.ArgumentParser(description="Print the logical date of the run for each as-of from FIRST to LAST.")
    parser.add_argument("first", type=date.fromisoformat, metavar="FIRST")
    parser.add_argument("last", type=date.fromisoformat, metavar="LAST")
    args = parser.parse_args(argv)
    if args.first > args.last:
        parser.error("FIRST is after LAST")
    print("\n".join(logical_dates(args.first, args.last)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
