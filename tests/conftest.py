import os
import sys
from datetime import date
from pathlib import Path

import db_dtypes
import duckdb
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "report"), str(ROOT / "tools"), str(ROOT / "ingestion"), str(ROOT / "migration"), str(ROOT / "airflow"), str(ROOT / "airflow" / "dags"),
                str(ROOT / "ops" / "maintenance")]

from sources import connect
from story import Story

SHORT = Story(seed=7, history_start=date(2026, 11, 25), horizon_end=date(2026, 12, 12),
              rate_cut=date(2026, 12, 5), campaign=(date(2026, 12, 3), date(2026, 12, 7)), fleet_switch=date(2026, 12, 6),
              kitchen_open_offsets=(-300, -200, -60, 0, 5), holidays=(date(2026, 12, 3),))


MIGRATIONS = sorted((ROOT / "supabase/migrations").iterdir())


class FakeSheet:
    def __init__(self, values=None):
        self.values, self.writes = [list(r) for r in values or []], 0

    def get_all_values(self):
        return [list(r) for r in self.values] or [[]]

    def clear(self):
        self.values = []

    def update(self, values=None, range_name=None):
        self.values, self.writes = [list(r) for r in values], self.writes + 1


class FakeBook:
    def __init__(self):
        self.tabs = {}

    def worksheet(self, name):
        return self.tabs.setdefault(name, FakeSheet())


def stamps(*values):
    return pd.to_datetime(list(values), utc=True)


class FakeLegacy:
    def __init__(self):
        self.queries = []
        self.db = duckdb.connect(config={"autoinstall_known_extensions": False, "autoload_known_extensions": False})
        self.db.execute("create macro local_date(stamp, zone) as cast(timezone(zone, stamp) as date)")
        self.db.execute("create schema bronze_kitchen")
        self.add("kitchens", pd.DataFrame({
            "kitchen_id": ["K01", "K05"], "city_zone": ["north", "south"],
            "opened_on": [date(2026, 12, 1), date(2026, 12, 2)]}))
        self.add("orders", pd.DataFrame({
            "order_id": ["O1", "O2"], "kitchen_id": ["K01", "K01"], "brand": ["bowl_house", "grill_lab"],
            "platform": ["own_app", "own_app"], "ordered_at": stamps("2026-12-01 16:30", "2026-12-01 17:30"),
            "subtotal": [185000.0, 90000.0], "discount": [0.0, 9000.0], "status": ["completed", "completed"]}))
        self.add("deliveries", pd.DataFrame({
            "order_id": ["O1", "O2", "O3"], "courier_type": ["third_party", "third_party", "third_party"],
            "picked_up_at": stamps("2026-12-01 16:40", "2026-12-01 17:40", "2026-12-01 16:50"),
            "delivered_at": stamps("2026-12-01 16:55", "2026-12-01 17:55", "2026-12-01 17:10"),
            "distance_km": [2.4, 3.1, 1.8], "rating": [5, 4, 4]}))

    def add(self, name, frame):
        self.db.register("source", frame.assign(_loaded_at=stamps("2026-12-02 01:00")[0]))
        self.db.execute(f"create table bronze_kitchen.{name} as select * from source")

    def query(self, sql):
        self.queries.append(sql)
        self.result = self.db.execute(sql.replace("date(", "local_date(")).fetch_arrow_table().to_pandas()
        return self

    def to_dataframe(self):
        dates = {column: db_dtypes.DateDtype() for column in self.result.columns if column == "opened_on"}
        return self.result.astype(dates)


def apply_migrations(conn):
    for path in MIGRATIONS:
        conn.execute(path.read_text(encoding="utf-8"))


@pytest.fixture
def empty_pg():
    dsn = os.environ.get("PLATFORM_TEST_PG_DSN")
    if not dsn:
        pytest.skip("PLATFORM_TEST_PG_DSN is unset")
    assert dsn != os.environ.get("PLATFORM_PG_DSN"), "the pg tests drop schemas, so they never run on the source database"
    conn = connect(dsn)
    conn.execute("drop schema if exists kitchen, story cascade")
    if not conn.execute("select 1 from pg_roles where rolname = 'anon'").fetchone():
        conn.execute("create role anon")
    yield conn
    conn.rollback()
    conn.close()


@pytest.fixture
def pg(empty_pg):
    apply_migrations(empty_pg)
    return empty_pg
