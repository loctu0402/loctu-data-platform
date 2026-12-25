from datetime import date

import pandas as pd
from conftest import SHORT

from generator import PRIMARY_KEYS, build_world, slice_window
from sources import FILE_TABLES, read_files, write_files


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
