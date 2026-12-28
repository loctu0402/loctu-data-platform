import json
from datetime import date, datetime, timezone

import pytest

from landing import EmptyFeedError, read_snapshot, snapshots, write_snapshot

NOW = datetime(2026, 12, 2, 0, 31, tzinfo=timezone.utc)


def test_a_snapshot_is_written_once_and_never_overwritten(tmp_path):
    rows = [{"obs_date": "2026-12-01", "usd_vnd": 25400.0}]
    first = write_snapshot(str(tmp_path), "fx", date(2026, 12, 1), rows, "frankfurter", NOW)
    assert first.endswith("fx/as_of=2026-12-01.json")
    assert write_snapshot(str(tmp_path), "fx", date(2026, 12, 1), [{"obs_date": "2026-12-01", "usd_vnd": 1.0}], "frankfurter", NOW) is None
    assert read_snapshot(str(tmp_path), "fx", date(2026, 12, 1))["rows"] == rows


def test_a_refetch_adds_a_sequence_and_reading_takes_the_latest(tmp_path):
    write_snapshot(str(tmp_path), "fx", date(2026, 12, 1), [{"obs_date": "2026-12-01", "usd_vnd": 1.0}], "frankfurter", NOW)
    second = write_snapshot(str(tmp_path), "fx", date(2026, 12, 1), [{"obs_date": "2026-12-01", "usd_vnd": 2.0}], "frankfurter", NOW, refetch=True)
    snap = read_snapshot(str(tmp_path), "fx", date(2026, 12, 1))
    assert second.endswith("as_of=2026-12-01.r1.json") and snap["rows"][0]["usd_vnd"] == 2.0
    assert snap["_meta"] == {"schema_version": 1, "key": "fx", "as_of": "2026-12-01", "generated_at": NOW.isoformat(), "source": "frankfurter"}


def test_an_interrupted_write_leaves_no_snapshot(tmp_path, monkeypatch):
    def cut_off(snapshot, file, **options):
        file.write("{\"rows\": [")
        raise OSError("disk full")

    rows = [{"obs_date": "2026-12-01", "usd_vnd": 25400.0}]
    with monkeypatch.context() as patch:
        patch.setattr(json, "dump", cut_off)
        with pytest.raises(OSError, match="disk full"):
            write_snapshot(str(tmp_path), "fx", date(2026, 12, 1), rows, "frankfurter", NOW)
    assert snapshots(str(tmp_path), "fx", date(2026, 12, 1))[1] == {}
    assert read_snapshot(str(tmp_path), "fx", date(2026, 12, 1)) is None
    assert write_snapshot(str(tmp_path), "fx", date(2026, 12, 1), rows, "frankfurter", NOW).endswith("fx/as_of=2026-12-01.json")
    assert read_snapshot(str(tmp_path), "fx", date(2026, 12, 1))["rows"] == rows


def test_an_empty_answer_writes_nothing(tmp_path):
    with pytest.raises(EmptyFeedError, match="fx returned no rows for 2026-12-01"):
        write_snapshot(str(tmp_path), "fx", date(2026, 12, 1), [], "frankfurter", NOW)
    assert not (tmp_path / "fx").exists()
