from datetime import date

import pytest

import fetch_sheets
from conftest import FakeBook
from fetch_market import FEEDS
from fetch_sheets import SheetShapeError


def test_holidays_cover_two_years_and_include_the_lunar_new_year():
    days = sorted(r["holiday_date"] for r in FEEDS["holidays"](date(2026, 12, 1)))
    assert days[0].startswith("2026-01") and days[-1].startswith("2027")
    assert len([d for d in days if "2027-01-25" <= d <= "2027-02-20"]) >= 4


def test_a_renamed_sheet_column_is_named(tmp_path):
    book = FakeBook()
    book.worksheet("monthly_targets").update(values=[["month", "kitchen", "platform", "target_orders", "target_net_revenue"]])
    book.worksheet("trailing_4w_rating").update(values=[["week_start", "kitchen_id", "rated_deliveries", "avg_rating"]])
    with pytest.raises(SheetShapeError, match="tab monthly_targets lacks column kitchen_id"):
        fetch_sheets.rows(book)
