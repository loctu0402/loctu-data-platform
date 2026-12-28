from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

import pytest
from platform_dates import as_of_for, as_of_today, logical_dates, main, until_for


def test_as_of_is_the_local_day_before_the_run():
    assert as_of_for(datetime(2026, 12, 2, 0, 30, tzinfo=ZoneInfo("Asia/Ho_Chi_Minh"))) == date(2026, 12, 1)


def test_a_utc_logical_date_still_maps_to_the_local_day():
    assert as_of_for(datetime(2026, 12, 1, 17, 30, tzinfo=timezone.utc)) == date(2026, 12, 1)


def test_intraday_runs_take_the_local_day_of_the_run():
    assert as_of_today(datetime(2026, 12, 2, 4, 0, tzinfo=timezone.utc)) == date(2026, 12, 2)
    assert as_of_today(datetime(2026, 12, 1, 17, 30, tzinfo=timezone.utc)) == date(2026, 12, 2)


def test_a_simulated_day_is_cut_15_minutes_after_the_run():
    assert until_for(datetime(2026, 12, 2, 10, 45, tzinfo=ZoneInfo("Asia/Ho_Chi_Minh"))) == "11:00"
    assert until_for(datetime(2026, 12, 2, 12, 45, tzinfo=timezone.utc)) == "20:00"


def test_logical_dates_invert_as_of():
    days = logical_dates(date(2026, 11, 30), date(2026, 12, 1))
    assert days == ["2026-12-01T00:30:00+07:00", "2026-12-02T00:30:00+07:00"]
    assert [as_of_for(datetime.fromisoformat(d)) for d in days] == [date(2026, 11, 30), date(2026, 12, 1)]


@pytest.mark.parametrize("read", [as_of_for, as_of_today, until_for])
def test_a_run_without_a_logical_date_has_no_as_of(read):
    with pytest.raises(ValueError, match="no logical date"):
        read(None)


def test_the_command_line_prints_one_logical_date_per_line(capsys):
    assert main(["2026-11-30", "2026-12-01"]) == 0
    assert capsys.readouterr().out.splitlines() == ["2026-12-01T00:30:00+07:00", "2026-12-02T00:30:00+07:00"]


def test_a_range_that_runs_backwards_is_refused(capsys):
    with pytest.raises(SystemExit) as stopped:
        main(["2026-12-01", "2026-11-30"])
    assert stopped.value.code == 2
    assert "FIRST is after LAST" in capsys.readouterr().err
