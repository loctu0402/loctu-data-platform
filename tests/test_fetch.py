from datetime import date

from fetch_market import FEEDS


def test_holidays_cover_two_years_and_include_the_lunar_new_year():
    days = sorted(r["holiday_date"] for r in FEEDS["holidays"](date(2026, 12, 1)))
    assert days[0].startswith("2026-01") and days[-1].startswith("2027")
    assert len([d for d in days if "2027-01-25" <= d <= "2027-02-20"]) >= 4
