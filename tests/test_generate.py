from datetime import date

import pytest
from conftest import SHORT, FakeBook

import generate
from generate import run
from generator import build_world, slice_window
from sources import AsOfError, read_frontier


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
