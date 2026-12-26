from datetime import date

import pandas as pd
from conftest import SHORT

from generator import PRIMARY_KEYS, build_world, slice_window
from sources import POSTGRES_TABLES, ensure_schema, read_frontier, read_table, upsert, write_frontier


def test_upsert_writes_new_rows_then_nothing_on_rerun(pg):
    frame = build_world(SHORT)["kitchen.orders"].head(50)
    ensure_schema(pg)
    assert upsert(pg, "kitchen.orders", frame) == 50
    assert upsert(pg, "kitchen.orders", frame) == 0


def test_upsert_counts_only_changed_rows(pg):
    frame = build_world(SHORT)["kitchen.orders"].head(50).reset_index(drop=True)
    ensure_schema(pg)
    upsert(pg, "kitchen.orders", frame)
    changed = frame.copy()
    changed.loc[0, "status"] = "cancelled" if changed.loc[0, "status"] == "completed" else "completed"
    assert upsert(pg, "kitchen.orders", changed) == 1


def test_every_table_round_trips_unchanged(pg):
    state = slice_window(build_world(SHORT), None, date(2026, 11, 27))
    ensure_schema(pg)
    for name in POSTGRES_TABLES:
        upsert(pg, name, state[name])
        expected = state[name].sort_values(PRIMARY_KEYS[name]).reset_index(drop=True)
        pd.testing.assert_frame_equal(read_table(pg, name), expected)


def test_frontier_starts_empty_and_round_trips(pg):
    ensure_schema(pg)
    assert read_frontier(pg) is None
    write_frontier(pg, date(2026, 12, 1))
    assert read_frontier(pg) == date(2026, 12, 1)
