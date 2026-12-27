from datetime import date

import pandas as pd
import pytest
from conftest import SHORT, FakeBook

from generator import LOCAL_TZ, PRIMARY_KEYS, build_world, slice_window
from sources import FILE_TABLES, read_files, read_tab, trailing_4w_rating, write_files, write_tab


def test_each_file_table_writes_one_partition_per_visible_day(tmp_path):
    world = build_world(SHORT)
    window = slice_window(world, date(2026, 12, 1), date(2026, 12, 3))
    write_files({t: window[t] for t in FILE_TABLES}, str(tmp_path), world)
    days = sorted(p.name for p in (tmp_path / "app" / "events").iterdir())
    assert days == ["day=2026-12-02", "day=2026-12-03"]


def test_unchanged_partitions_are_not_rewritten(tmp_path):
    world = build_world(SHORT)
    frames = {t: slice_window(world, date(2026, 12, 1), date(2026, 12, 3))[t] for t in FILE_TABLES}
    assert write_files(frames, str(tmp_path), world) > 0
    assert write_files(frames, str(tmp_path), world) == 0


def test_every_file_table_reads_back_equal(tmp_path):
    world = build_world(SHORT)
    state = slice_window(world, None, date(2026, 11, 27))
    write_files({t: state[t] for t in FILE_TABLES}, str(tmp_path), world)
    for name in FILE_TABLES:
        expected = state[name].sort_values(PRIMARY_KEYS[name]).reset_index(drop=True)
        pd.testing.assert_frame_equal(read_files(str(tmp_path), name), expected)


def test_a_table_with_no_partition_is_named_with_its_folder(tmp_path):
    with pytest.raises(FileNotFoundError, match="no app.events partition under"):
        read_files(str(tmp_path), "app.events")


def test_rating_averages_the_28_days_before_each_sunday():
    stamp = lambda day: pd.Timestamp(day, tz=LOCAL_TZ).tz_convert("UTC") + pd.Timedelta(minutes=30)
    orders = pd.DataFrame({"order_id": ["A", "B", "C"], "kitchen_id": ["K01", "K01", "K01"]})
    deliveries = pd.DataFrame({"order_id": ["A", "B", "C"], "rating": [4, 5, 1],
                               "delivered_at": [stamp("2026-11-02"), stamp("2026-11-29"), stamp("2026-11-01")]})
    out = trailing_4w_rating(orders, deliveries, date(2026, 11, 30))
    last = out[out["week_start"] == date(2026, 11, 23)].iloc[0]
    assert (last["rated_deliveries"], last["avg_rating"]) == (2, 4.5)


def test_rating_on_the_story_stays_in_range_and_ends_before_the_as_of():
    state = slice_window(build_world(SHORT), None, date(2026, 12, 9))
    out = trailing_4w_rating(state["kitchen.orders"], state["kitchen.deliveries"], date(2026, 12, 9))
    assert out["avg_rating"].between(1, 5).all()
    assert all(d.weekday() == 0 for d in out["week_start"]) and max(out["week_start"]) == date(2026, 11, 30)


def test_a_tab_is_written_once_and_reads_back_typed():
    sheet = FakeBook().worksheet("monthly_targets")
    t = slice_window(build_world(SHORT), None, date(2026, 12, 1))["targets.monthly"]
    assert write_tab(t, sheet) is True and write_tab(t, sheet) is False and sheet.writes == 1
    pd.testing.assert_frame_equal(read_tab(sheet, t), t.sort_values(PRIMARY_KEYS["targets.monthly"]).reset_index(drop=True))
