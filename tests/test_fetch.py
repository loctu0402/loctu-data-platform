import json
from datetime import date, datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from gspread.auth import READONLY_SCOPES

import fetch_market
import fetch_sheets
from conftest import FakeBook
from fetch_market import FEEDS
from fetch_sheets import SheetShapeError
from landing import read_snapshot


def fixture_get(feed):
    answer = json.loads((Path(__file__).parent / "fixtures" / "feeds" / f"{feed}.json").read_text(encoding="utf-8"))
    return lambda *args, **kwargs: SimpleNamespace(json=lambda: answer, raise_for_status=lambda: None)


def test_holidays_cover_two_years_and_include_the_lunar_new_year():
    days = sorted(r["holiday_date"] for r in FEEDS["holidays"](date(2026, 12, 1)))
    assert days[0].startswith("2026-01") and days[-1].startswith("2027")
    assert len([d for d in days if "2027-01-25" <= d <= "2027-02-20"]) >= 4


@pytest.mark.parametrize("feed,row", [("weather", {"obs_date": "2026-12-01", "temp_max_c": 33.9, "temp_min_c": 25.3, "rain_mm": 0.0}),
                                      ("fx", {"obs_date": "2026-12-01", "usd_vnd": 25894.0}),
                                      ("oil", {"obs_date": "2026-11-30", "brent_usd": 95.66}),
                                      ("gold", {"obs_date": "2026-11-30", "gold_usd_oz": 3665.8})])
def test_each_feed_parses_its_captured_answer(feed, row):
    assert FEEDS[feed](date(2026, 12, 1), get=fixture_get(feed)) == [row]


def test_a_day_that_has_not_finished_is_refused_before_any_feed(tmp_path, capsys):
    with pytest.raises(SystemExit):
        fetch_market.main(["--feed", "all", "--as-of", "2999-01-01", "--root", str(tmp_path)])
    assert "2999-01-01 has not finished" in capsys.readouterr().err and not list(tmp_path.iterdir())


class Clock(datetime):
    @classmethod
    def now(cls, tz=None):
        return datetime(2026, 12, 1, 23, 30, tzinfo=timezone.utc).astimezone(tz)


def test_today_in_the_business_time_zone_has_not_finished(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch_market, "datetime", Clock)
    monkeypatch.setitem(FEEDS, "fx", lambda as_of, get=None: [{"obs_date": "2026-12-01", "usd_vnd": 25400.0}])
    with pytest.raises(SystemExit):
        fetch_market.main(["--feed", "fx", "--as-of", "2026-12-02", "--root", str(tmp_path)])
    assert fetch_market.main(["--feed", "fx", "--as-of", "2026-12-01", "--root", str(tmp_path)]) == 0


def test_a_day_without_readings_gives_no_weather_row():
    answer = {"daily": {"time": ["2026-12-01"], "temperature_2m_max": [None], "temperature_2m_min": [None], "rain_sum": [None]}}
    get = lambda *args, **kwargs: SimpleNamespace(json=lambda: answer, raise_for_status=lambda: None)
    assert FEEDS["weather"](date(2026, 12, 1), get=get) == []


def test_a_price_feed_asks_for_the_week_that_ended_before_the_as_of():
    asked = []

    def get(url, **kwargs):
        asked.append((url, kwargs))
        return fixture_get("oil")()

    FEEDS["oil"](date(2026, 12, 1), get=get)
    url, kwargs = asked[0]
    assert url == "https://query1.finance.yahoo.com/v8/finance/chart/BZ=F"
    assert kwargs["params"] == {"period1": 1795478400, "period2": 1796083200, "interval": "1d"}
    assert kwargs["headers"] == {"User-Agent": "market-feed/1.0"}
    FEEDS["gold"](date(2026, 12, 1), get=get)
    assert asked[1][0] == "https://query1.finance.yahoo.com/v8/finance/chart/GC=F"


def test_a_summer_bar_asked_for_in_winter_keeps_its_own_day():
    meta = {"gmtoffset": -18000, "exchangeTimezoneName": "America/New_York"}
    answer = {"chart": {"result": [{"meta": meta, "timestamp": [1793332800], "indicators": {"quote": [{"close": [3600.0]}]}}]}}
    get = lambda *args, **kwargs: SimpleNamespace(json=lambda: answer, raise_for_status=lambda: None)
    assert FEEDS["gold"](date(2026, 11, 2), get=get) == [{"obs_date": "2026-10-30", "gold_usd_oz": 3600.0}]


def test_a_week_without_a_close_gives_no_price_row():
    answer = {"chart": {"result": [{"meta": {"exchangeTimezoneName": "America/New_York"},"timestamp": [1796014800], "indicators": {"quote": [{"close": [None]}]}}]}}
    get = lambda *args, **kwargs: SimpleNamespace(json=lambda: answer, raise_for_status=lambda: None)
    assert FEEDS["gold"](date(2026, 12, 1), get=get) == []


def test_one_failing_feed_does_not_stop_the_others(tmp_path, monkeypatch):
    def broken(as_of, get=None):
        raise RuntimeError("quota")
    monkeypatch.setitem(FEEDS, "gold", broken)
    monkeypatch.setitem(FEEDS, "fx", lambda as_of, get=None: [{"obs_date": "2026-12-01", "usd_vnd": 25400.0}])
    code = fetch_market.main(["--feed", "gold", "--feed", "fx", "--as-of", "2026-12-01", "--root", str(tmp_path)])
    assert code == 3 and (tmp_path / "fx" / "as_of=2026-12-01.json").exists() and not (tmp_path / "gold").exists()


def test_a_refetch_gets_past_a_snapshot_that_cannot_be_read(tmp_path, monkeypatch):
    monkeypatch.setitem(FEEDS, "fx", lambda as_of, get=None: [{"obs_date": "2026-12-01", "usd_vnd": 25400.0}])
    (tmp_path / "fx").mkdir()
    (tmp_path / "fx" / "as_of=2026-12-01.json").write_text("{\"rows\": [", encoding="utf-8")
    args = ["--feed", "fx", "--as-of", "2026-12-01", "--root", str(tmp_path)]
    assert fetch_market.main(args) == 3
    assert fetch_market.main([*args, "--refetch"]) == 0
    assert read_snapshot(str(tmp_path), "fx", date(2026, 12, 1))["rows"][0]["usd_vnd"] == 25400.0


def test_a_renamed_sheet_column_is_named():
    book = FakeBook()
    book.worksheet("monthly_targets").update(values=[["month", "kitchen", "platform", "target_orders", "target_net_revenue"]])
    book.worksheet("trailing_4w_rating").update(values=[["week_start", "kitchen_id", "rated_deliveries", "avg_rating"]])
    with pytest.raises(SheetShapeError, match="tab monthly_targets lacks column kitchen_id"):
        fetch_sheets.rows(book)


def test_a_blank_header_cell_is_named():
    book = FakeBook()
    book.worksheet("monthly_targets").update(values=[["month", "kitchen_id", "", "platform", "target_orders", "target_net_revenue"],
                                                     ["2026-12-01", "K01", "", "own_app", "900", "150000000"]])
    with pytest.raises(SheetShapeError, match="tab monthly_targets has a blank header cell"):
        fetch_sheets.rows(book)


def test_a_tab_with_only_its_header_is_named():
    book = FakeBook()
    book.worksheet("monthly_targets").update(values=[["month", "kitchen_id", "platform", "target_orders", "target_net_revenue"]])
    with pytest.raises(SheetShapeError, match="tab monthly_targets lacks a data row"):
        fetch_sheets.rows(book)


def test_the_sheet_reader_snapshots_both_tabs_once(tmp_path, monkeypatch):
    book = FakeBook()
    book.worksheet("monthly_targets").update(values=[["month", "kitchen_id", "platform", "target_orders", "target_net_revenue"],
                                                     ["2026-12-01", "K01", "own_app", "900", "150000000"]])
    book.worksheet("trailing_4w_rating").update(values=[["week_start", "kitchen_id", "rated_deliveries", "avg_rating"],
                                                        ["2026-11-23", "K01", "40", "4.4"]])
    monkeypatch.setenv("PLATFORM_OPS_SHEET_ID", "fake")
    asked = []
    monkeypatch.setattr(fetch_sheets, "open_ops_book", lambda sheet_id, scopes: asked.append(scopes) or book)
    args = ["--as-of", "2026-12-01", "--root", str(tmp_path)]
    written = ["ops_monthly_targets/as_of=2026-12-01.json", "ops_trailing_4w_rating/as_of=2026-12-01.json"]
    for _ in range(2):
        assert fetch_sheets.main(args) == 0
        assert sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*.json")) == written
    book.worksheet("monthly_targets").update(values=[["month", "kitchen"]])
    assert fetch_sheets.main(["--as-of", "2026-12-02", "--root", str(tmp_path / "renamed")]) == 2
    assert not (tmp_path / "renamed").exists()
    assert asked == [READONLY_SCOPES] * 3


def test_a_refetch_of_the_sheet_writes_the_next_copy_of_both_tabs(tmp_path, monkeypatch):
    book = FakeBook()
    book.worksheet("monthly_targets").update(values=[["month", "kitchen_id", "platform", "target_orders", "target_net_revenue"],
                                                     ["2026-12-01", "K01", "own_app", "900", "150000000"]])
    book.worksheet("trailing_4w_rating").update(values=[["week_start", "kitchen_id", "rated_deliveries", "avg_rating"],
                                                        ["2026-11-23", "K01", "40", "4.4"]])
    monkeypatch.setenv("PLATFORM_OPS_SHEET_ID", "fake")
    monkeypatch.setattr(fetch_sheets, "open_ops_book", lambda sheet_id, scopes: book)
    args = ["--as-of", "2026-12-01", "--root", str(tmp_path)]
    assert fetch_sheets.main(args) == 0
    assert fetch_sheets.main([*args, "--refetch"]) == 0
    assert sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*.r1.json")) == [
        "ops_monthly_targets/as_of=2026-12-01.r1.json", "ops_trailing_4w_rating/as_of=2026-12-01.r1.json"]


def test_an_empty_tab_lacks_its_first_column():
    with pytest.raises(SheetShapeError, match="tab monthly_targets lacks column month"):
        fetch_sheets.rows(FakeBook())
