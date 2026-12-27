import argparse
import os
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pandas as pd
from fsspec.core import url_to_fs

from landing import read_snapshot, snapshots
from sources import FILE_TABLES, HISTORY_TABLES, history_path, partition_path, read_files, read_partition

sys.path.append(str(Path(__file__).resolve().parents[1] / "tools"))

import sf

RAW_TABLES = {
    "wallet.accounts": ("WALLET", "ACCOUNTS"),
    "wallet.transactions": ("WALLET", "TRANSACTIONS"),
    "wallet.daily_rates": ("WALLET", "DAILY_RATES"),
    "app.events": ("APP", "EVENTS"),
    "ops_monthly_targets": ("OPS", "MONTHLY_TARGETS"),
    "ops_trailing_4w_rating": ("OPS", "TRAILING_4W_RATING"),
    "holidays": ("MARKET", "HOLIDAYS"),
    "weather": ("MARKET", "WEATHER_DAILY"),
    "fx": ("MARKET", "FX_DAILY"),
    "oil": ("MARKET", "OIL_DAILY"),
    "gold": ("MARKET", "GOLD_DAILY"),
    "kitchen.kitchens": ("KITCHEN_HISTORY", "KITCHENS"),
    "kitchen.orders": ("KITCHEN_HISTORY", "ORDERS"),
    "kitchen.deliveries": ("KITCHEN_HISTORY", "DELIVERIES"),
}
SOURCES = {
    "files": list(FILE_TABLES),
    "ops": ["ops_monthly_targets", "ops_trailing_4w_rating"],
    "market": ["holidays", "weather", "fx", "oil", "gold"],
}
DAILY_FEEDS = ["weather", "fx", "oil", "gold"]


def raw_database():
    return os.environ.get("RAW_DATABASE") or "RAW"


def days_to_load(as_of, last):
    if last is None:
        return None
    first = min(last, as_of - timedelta(days=1))
    return [first + timedelta(days=offset) for offset in range((as_of - first).days + 1)]


def file_frames(root, as_of, last):
    fs, _ = url_to_fs(root)
    frames = {}
    for table in SOURCES["files"]:
        days = days_to_load(as_of, last)
        if days is None:
            written = [date.fromisoformat(path.rsplit("day=", 1)[1].split("/")[0])
                       for path in fs.glob(partition_path(root, table, "*"))]
            days = sorted(day for day in written if day <= as_of)
            if not days:
                raise FileNotFoundError(f"no {table} partition up to {as_of} under {root}")
        frames[table] = pd.concat(
            [read_files(root, table, [day]).assign(_SOURCE_FILE=partition_path(root, table, day)) for day in days],
            ignore_index=True)
    return frames


def feed_frames(root, feeds, as_of, last):
    fs, _ = url_to_fs(root)
    frames = {}
    for feed in feeds:
        days = days_to_load(as_of, last) if feed in DAILY_FEEDS else [as_of]
        if days is None:
            written = {date.fromisoformat(path.rsplit("as_of=", 1)[1][:10]) for path in fs.glob(f"{root}/{feed}/as_of=*.json")}
            days = sorted(day for day in written | {as_of} if day <= as_of)
        parts = []
        for day in days:
            snapshot = read_snapshot(root, feed, day)
            if not snapshot:
                print(f"no snapshot for {feed} on {day}, skipped")
                continue
            _, found = snapshots(root, feed, day)
            name = found[max(found)].rsplit("/", 1)[1]
            parts.append(pd.DataFrame(snapshot["rows"]).assign(_SOURCE_FILE=f"{root}/{feed}/{name}"))
        if parts:
            frames[feed] = pd.concat(parts, ignore_index=True)
    return frames


def history_frames(root, cut):
    fs, _ = url_to_fs(root)
    frames = {}
    for table in HISTORY_TABLES:
        path = history_path(root, cut, table)
        frames[table] = read_partition(fs, path).assign(_ORIGIN="legacy_export", _CUT_DATE=cut, _SOURCE_FILE=path)
    frames["kitchen.orders"] = frames["kitchen.orders"].assign(customer_phone=pd.Series(dtype="string"))
    return frames


def last_loaded(conn, source):
    return sf.scalar(conn, f"select max(as_of) from {raw_database()}.AUDIT.LOAD_LOG where source = '{source}'")


def load(conn, frames, as_of, batch_id, source):
    database, loaded_at = raw_database(), datetime.now(timezone.utc)
    counts = {name: sf.append(conn, frame.assign(_LOADED_AT=loaded_at, _BATCH_ID=batch_id), database, *RAW_TABLES[name])
              for name, frame in frames.items()}
    if counts:
        log = pd.DataFrame(
            [(as_of, source, ".".join(RAW_TABLES[name]), rows, batch_id, loaded_at) for name, rows in counts.items()],
            columns=["AS_OF", "SOURCE", "TABLE_NAME", "ROWS_LOADED", "BATCH_ID", "LOADED_AT"])
        sf.append(conn, log, database, "AUDIT", "LOAD_LOG")
    return counts


def main(argv=None):
    parser = argparse.ArgumentParser(description="Append files, snapshots or the exported history into the raw database.")
    day = parser.add_mutually_exclusive_group(required=True)
    day.add_argument("--as-of", type=date.fromisoformat)
    day.add_argument("--cut", type=date.fromisoformat)
    parser.add_argument("--source", choices=[*SOURCES, "history", "all"], default="all")
    args = parser.parse_args(argv)
    if (args.source == "history") != (args.cut is not None):
        parser.error("--cut goes with --source history, and only with it")
    batch_id = uuid4().hex
    with sf.connect("PLATFORM_LOADER") as conn:
        for source in SOURCES if args.source == "all" else [args.source]:
            if source == "history":
                if sf.scalar(conn, f"select count(*) from {raw_database()}.AUDIT.LOAD_LOG "
                                   f"where source = 'history' and as_of = date '{args.cut}'"):
                    print(f"history for cut {args.cut} is already loaded, nothing appended")
                    continue
                frames = history_frames(os.environ["PLATFORM_LANDING_ROOT"], args.cut)
            elif source == "files":
                frames = file_frames(os.environ["PLATFORM_FILES_ROOT"], args.as_of, last_loaded(conn, source))
            else:
                frames = feed_frames(os.environ["PLATFORM_LANDING_ROOT"], SOURCES[source], args.as_of, last_loaded(conn, source))
            for name, rows in load(conn, frames, args.as_of or args.cut, batch_id, source).items():
                print(f"{'.'.join(RAW_TABLES[name])}: {rows} rows appended")
    return 0


if __name__ == "__main__":
    sys.exit(main())
