import os
from contextlib import nullcontext
from datetime import date
from types import SimpleNamespace

import legacy_load
import pandas as pd
import pytest
from conftest import SHORT, FakeBook

from generate import run
from generator import PRIMARY_KEYS, build_world, slice_window
from legacy_load import bronze_name, check_frontier, read_sources
from sources import FILE_TABLES, POSTGRES_TABLES, AsOfError


def test_read_sources_returns_the_state_at_the_frontier(pg, tmp_path):
    run(date(2026, 12, 2), SHORT, pg, str(tmp_path), FakeBook())
    frames = read_sources(pg, str(tmp_path))
    state = slice_window(build_world(SHORT), None, date(2026, 12, 2))
    state["kitchen.orders"] = state["kitchen.orders"].drop(columns="customer_phone")
    assert set(frames) == {*POSTGRES_TABLES, *FILE_TABLES}
    for name, frame in frames.items():
        expected = state[name].sort_values(PRIMARY_KEYS[name]).reset_index(drop=True)
        pd.testing.assert_frame_equal(frame, expected)


@pytest.mark.parametrize("as_of", [date(2026, 12, 1), date(2026, 12, 3)])
def test_legacy_load_refuses_another_day_than_the_frontier(as_of, pg, tmp_path):
    run(date(2026, 12, 2), SHORT, pg, str(tmp_path), FakeBook())
    with pytest.raises(AsOfError, match="sources hold data through 2026-12-02"):
        check_frontier(pg, as_of)


def test_main_loads_bronze_only_for_the_frontier_day(pg, tmp_path, monkeypatch):
    run(date(2026, 12, 2), SHORT, pg, str(tmp_path), FakeBook())
    monkeypatch.setenv("PLATFORM_PG_DSN", os.environ["PLATFORM_TEST_PG_DSN"])
    monkeypatch.setenv("PLATFORM_FILES_ROOT", str(tmp_path))
    loaded = []
    monkeypatch.setattr(legacy_load, "load_bigquery", lambda tables, *a: loaded.append(tables))
    assert legacy_load.main(["--as-of", "2026-12-01"]) == 2
    assert loaded == []
    assert legacy_load.main(["--as-of", "2026-12-02"]) == 0
    [tables] = loaded
    assert set(tables) == {bronze_name(t) for t in [*POSTGRES_TABLES, *FILE_TABLES]}
    assert len(tables) == 7
    assert "customer_phone" not in tables["bronze_kitchen.orders"]


def test_the_loader_reads_the_sources_read_only(monkeypatch):
    conn = SimpleNamespace(read_only=None)
    seen = []

    def stop(conn, as_of):
        seen.append(conn.read_only)
        raise AsOfError("stop")

    monkeypatch.setenv("PLATFORM_PG_DSN", "unused")
    monkeypatch.setattr(legacy_load, "connect", lambda dsn: nullcontext(conn))
    monkeypatch.setattr(legacy_load, "check_frontier", stop)
    assert legacy_load.main(["--as-of", "2026-12-01"]) == 2
    assert seen == [True]


def test_bronze_names_keep_the_dataset_per_source():
    assert bronze_name("wallet.accounts") == "bronze_wallet.accounts"
    assert bronze_name("app.events") == "bronze_app.events"
