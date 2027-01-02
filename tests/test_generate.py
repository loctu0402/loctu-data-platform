from datetime import date, time

import pandas as pd
import psycopg
import pytest
from conftest import SHORT, FakeBook

import generate
from generate import run, run_partial, write_samples
from generator import LOCAL_TZ, build_world, slice_window
from sources import AsOfError, read_frontier, read_table


def test_first_run_bootstraps_the_history(pg, tmp_path):
    s = run(date(2026, 12, 1), SHORT, pg, str(tmp_path), FakeBook())
    state = slice_window(build_world(SHORT), None, date(2026, 12, 1))
    assert read_frontier(pg) == date(2026, 12, 1)
    assert s["postgres"]["kitchen.orders"] == len(state["kitchen.orders"]) and s["tabs"]["monthly_targets"] is True


def test_rerun_of_the_same_as_of_changes_nothing(pg, tmp_path):
    book = FakeBook()
    run(date(2026, 12, 1), SHORT, pg, str(tmp_path), book)
    s = run(date(2026, 12, 1), SHORT, pg, str(tmp_path), book)
    assert set(s["postgres"].values()) == {0} and s["files"] == 0 and set(s["tabs"].values()) == {False}


def test_an_older_as_of_than_the_frontier_is_refused(pg, tmp_path):
    run(date(2026, 12, 2), SHORT, pg, str(tmp_path), FakeBook())
    with pytest.raises(AsOfError, match="sources hold data through 2026-12-02"):
        run(date(2026, 12, 1), SHORT, pg, str(tmp_path), FakeBook())


def test_a_failing_sink_leaves_the_frontier_where_it_was(pg, tmp_path, monkeypatch):
    run(date(2026, 12, 1), SHORT, pg, str(tmp_path), FakeBook())
    monkeypatch.setattr(generate, "write_files", lambda *a: (_ for _ in ()).throw(RuntimeError("storage down")))
    with pytest.raises(RuntimeError):
        run(date(2026, 12, 2), SHORT, pg, str(tmp_path), FakeBook())
    assert read_frontier(pg) == date(2026, 12, 1)


def test_a_partial_day_writes_only_orders_before_the_hour(pg, tmp_path):
    run(date(2026, 12, 1), SHORT, pg, str(tmp_path), FakeBook())
    changed = run_partial(date(2026, 12, 2), time(13, 0), SHORT, pg)
    local = read_table(pg, "kitchen.orders")["ordered_at"].dt.tz_convert(LOCAL_TZ)
    today = local[local.dt.date == date(2026, 12, 2)]
    assert len(today) == changed["kitchen.orders"] > 0 and (today.dt.hour < 13).all()
    assert read_frontier(pg) == date(2026, 12, 1)


def test_the_full_day_after_a_partial_adds_only_the_rest(pg, tmp_path):
    book = FakeBook()
    run(date(2026, 12, 1), SHORT, pg, str(tmp_path), book)
    part = run_partial(date(2026, 12, 2), time(13, 0), SHORT, pg)
    full = run(date(2026, 12, 2), SHORT, pg, str(tmp_path), book)
    window = slice_window(build_world(SHORT), date(2026, 12, 1), date(2026, 12, 2))
    assert part["kitchen.orders"] + full["postgres"]["kitchen.orders"] == len(window["kitchen.orders"])


def test_a_partial_day_needs_the_day_before(pg, tmp_path):
    run(date(2026, 12, 1), SHORT, pg, str(tmp_path), FakeBook())
    with pytest.raises(AsOfError, match="needs the day before to be complete"):
        run_partial(date(2026, 12, 3), time(13, 0), SHORT, pg)


def test_a_source_without_its_tables_stops_the_run_with_the_error_of_the_database(empty_pg, tmp_path):
    with pytest.raises(psycopg.errors.UndefinedTable):
        run(date(2026, 12, 1), SHORT, empty_pg, str(tmp_path), FakeBook())


def test_samples_hold_every_source_and_stay_small(tmp_path):
    write_samples(SHORT, str(tmp_path), (date(2026, 12, 1), date(2026, 12, 2)))
    names = {p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*") if p.is_file()}
    assert {"kitchen/orders.csv", "ops/monthly_targets.csv", "ops/trailing_4w_rating.csv"} <= names
    assert any(n.startswith("wallet/transactions/day=") for n in names) and any(n.endswith(".json") for n in names)
    assert max(p.stat().st_size for p in tmp_path.rglob("*") if p.is_file()) < 200_000
    orders = pd.read_csv(tmp_path / "kitchen" / "orders.csv")
    deliveries = pd.read_csv(tmp_path / "kitchen" / "deliveries.csv")
    assert len(orders) == 200 and len(deliveries) > 0 and deliveries["order_id"].isin(orders["order_id"]).all()
