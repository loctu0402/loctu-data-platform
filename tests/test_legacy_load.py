from datetime import date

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


def test_bronze_names_keep_the_dataset_per_source():
    assert bronze_name("wallet.accounts") == "bronze_wallet.accounts"
    assert bronze_name("app.events") == "bronze_app.events"
