import argparse
import os
import sys
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

import holidays
import requests

from generator import LOCAL_TZ
from landing import read_snapshot, write_snapshot

SOURCE = {
    "holidays": "https://holidays.readthedocs.io/en/latest/",
    "weather": "https://open-meteo.com/en/docs/historical-weather-api",
    "fx": "https://frankfurter.dev/",
}


def holiday_rows(as_of, get=requests.get):
    days = holidays.country_holidays("VN", years=(as_of.year, as_of.year + 1), language="en_US")
    return [{"holiday_date": str(day), "holiday_name": name} for day, name in sorted(days.items())]


def weather_rows(as_of, get=requests.get):
    response = get("https://archive-api.open-meteo.com/v1/archive", timeout=30, params={
        "latitude": 10.82, "longitude": 106.63, "start_date": str(as_of), "end_date": str(as_of),
        "daily": "temperature_2m_max,temperature_2m_min,rain_sum", "timezone": LOCAL_TZ,
    })
    response.raise_for_status()
    daily = response.json()["daily"]
    days = zip(daily["time"], daily["temperature_2m_max"], daily["temperature_2m_min"], daily["rain_sum"])
    return [{"obs_date": day, "temp_max_c": high, "temp_min_c": low, "rain_mm": rain} for day, high, low, rain in days if None not in (high, low, rain)]


def fx_rows(as_of, get=requests.get):
    if as_of > datetime.now(ZoneInfo(LOCAL_TZ)).date():
        raise ValueError(f"{as_of} has not started, and the provider would answer with an earlier rate")
    response = get("https://api.frankfurter.dev/v2/rate/USD/VND", timeout=30, params={"date": str(as_of)})
    response.raise_for_status()
    answer = response.json()
    return [{"obs_date": answer["date"], "usd_vnd": float(answer["rate"])}]


FEEDS = {"holidays": holiday_rows, "weather": weather_rows, "fx": fx_rows}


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
