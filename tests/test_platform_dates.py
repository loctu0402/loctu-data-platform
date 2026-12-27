from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

import pytest
from platform_dates import as_of_for, logical_dates, main


def test_as_of_is_the_local_day_before_the_run():
    assert as_of_for(datetime(2026, 12, 2, 0, 30, tzinfo=ZoneInfo("Asia/Ho_Chi_Minh"))) == date(2026, 12, 1)


def test_a_utc_logical_date_still_maps_to_the_local_day():
    assert as_of_for(datetime(2026, 12, 1, 17, 30, tzinfo=timezone.utc)) == date(2026, 12, 1)


def test_logical_dates_invert_as_of():
    days = logical_dates(date(2026, 11, 30), date(2026, 12, 1))
    assert days == ["2026-12-01T00:30:00+07:00", "2026-12-02T00:30:00+07:00"]
    assert [as_of_for(datetime.fromisoformat(d)) for d in days] == [date(2026, 11, 30), date(2026, 12, 1)]


def test_a_run_without_a_logical_date_has_no_as_of():
    with pytest.raises(ValueError, match="no logical date"):
        as_of_for(None)


def test_the_command_line_prints_one_logical_date_per_line(capsys):
    assert main(["2026-11-30", "2026-12-01"]) == 0
    assert capsys.readouterr().out.splitlines() == ["2026-12-01T00:30:00+07:00", "2026-12-02T00:30:00+07:00"]


def test_a_range_that_runs_backwards_is_refused(capsys):
    with pytest.raises(SystemExit) as stopped:
        main(["2026-12-01", "2026-11-30"])
    assert stopped.value.code == 2
    assert "FIRST is after LAST" in capsys.readouterr().err
