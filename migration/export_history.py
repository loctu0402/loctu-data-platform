import argparse
import os
import sys
from datetime import date
from pathlib import Path

from fsspec.core import url_to_fs

ROOT = Path(__file__).resolve().parents[1]
sys.path += [str(ROOT / "ingestion"), str(ROOT / "tools")]

import bq
from generator import LOCAL_TZ
from sources import DTYPES, HISTORY_TABLES, history_path

LOCAL_DAYS = {
    "kitchen.kitchens": "opened_on",
    "kitchen.orders": f"date(ordered_at, '{LOCAL_TZ}')",
    "kitchen.deliveries": f"date(delivered_at, '{LOCAL_TZ}')",
}


def bronze_name(table: str) -> str:
    return f"bronze_{table}"


def export(conn, table: str, cut: date, root: str) -> str:
    if table not in HISTORY_TABLES:
        raise ValueError(f"{table} is not a history table")
    path = history_path(root, cut, table)
    fs, _ = url_to_fs(root)
    if fs.exists(path):
        raise FileExistsError(f"{path} already exists; the history is exported once")
    dtypes = {column: dtype for column, dtype in DTYPES[table].items() if column != "customer_phone"}
    query = f"select {', '.join(dtypes)} from {bronze_name(table)} where {LOCAL_DAYS[table]} <= date '{cut}'"
    frame = bq.frame(conn, query).astype(dtypes)
    if frame.empty:
        raise ValueError(f"no {table} rows up to {cut}, nothing written")
    fs.makedirs(path.rsplit("/", 1)[0], exist_ok=True)
    with fs.open(path, "wb") as file:
        frame.to_parquet(file, index=False)
    return path


def main(argv=None):
    parser = argparse.ArgumentParser(description="Export the legacy database tables up to a cut date to parquet, once.")
    parser.add_argument("--cut", type=date.fromisoformat, required=True)
    parser.add_argument("--table", choices=[*HISTORY_TABLES, "all"], default="all")
    args = parser.parse_args(argv)
    conn = bq.connect()
    for table in HISTORY_TABLES if args.table == "all" else [args.table]:
        print(export(conn, table, args.cut, os.environ["PLATFORM_LANDING_ROOT"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
