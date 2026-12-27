import os
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "report"), str(ROOT / "tools"), str(ROOT / "ingestion"), str(ROOT / "airflow" / "dags")]

from sources import connect
from story import Story

SHORT = Story(seed=7, history_start=date(2026, 11, 25), horizon_end=date(2026, 12, 12),
              rate_cut=date(2026, 12, 5), campaign=(date(2026, 12, 3), date(2026, 12, 7)), fleet_switch=date(2026, 12, 6),
              kitchen_open_offsets=(-300, -200, -60, 0, 5))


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


@pytest.fixture
def pg():
    dsn = os.environ.get("PLATFORM_TEST_PG_DSN")
    if not dsn:
        pytest.skip("PLATFORM_TEST_PG_DSN is unset")
    assert dsn != os.environ.get("PLATFORM_PG_DSN"), "the pg tests drop schemas, so they never run on the source database"
    conn = connect(dsn)
    conn.execute("drop schema if exists kitchen, story cascade")
    yield conn
    conn.rollback()
    conn.close()
