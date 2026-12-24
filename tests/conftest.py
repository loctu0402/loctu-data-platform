import os
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "report"), str(ROOT / "tools"), str(ROOT / "ingestion")]

from sources import connect
from story import Story

SHORT = Story(seed=7, history_start=date(2026, 11, 25), horizon_end=date(2026, 12, 12),
              rate_cut=date(2026, 12, 5), campaign=(date(2026, 12, 3), date(2026, 12, 7)), fleet_switch=date(2026, 12, 6),
              kitchen_open_offsets=(-300, -200, -60, 0, 5))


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
