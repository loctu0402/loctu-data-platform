from datetime import date
from pathlib import Path

import pandas as pd
from conftest import SHORT

import generator
from generator import LOCAL_TZ, TABLES, build_world
from story import load_story


def test_story_file_holds_the_committed_dates():
    s = load_story()
    assert (s.seed, s.history_start, s.horizon_end) == (7, date(2026, 6, 1), date(2027, 2, 28))
    assert s.rate_cut == date(2026, 10, 20) and s.campaign == (date(2026, 11, 9), date(2026, 11, 15))
    assert s.fleet_switch == date(2026, 10, 5) and s.kitchen_open_offsets == (-300, -200, -60, 0, 50)


def test_world_is_deterministic():
    a, b = build_world.__wrapped__(SHORT), build_world.__wrapped__(SHORT)
    for name in TABLES:
        if name in a:
            pd.testing.assert_frame_equal(a[name], b[name])


def test_generator_never_reads_the_clock():
    text = Path(generator.__file__).read_text(encoding="utf-8")
    assert "today(" not in text and "now(" not in text


def test_rates_change_on_the_rate_cut_day():
    rates = build_world(SHORT)["wallet.daily_rates"].set_index("rate_date")["annual_rate"]
    assert rates[date(2026, 12, 4)] == 0.045 and rates[date(2026, 12, 5)] == 0.038
    assert min(rates.index) == SHORT.history_start and max(rates.index) == SHORT.horizon_end


def test_campaign_days_sign_up_through_the_campaign():
    acc = build_world(SHORT)["wallet.accounts"]
    day = acc["opened_at"].dt.tz_convert(LOCAL_TZ).dt.date
    inside = acc[(day >= date(2026, 12, 3)) & (day <= date(2026, 12, 7))]
    assert len(inside) > 0 and (inside["acquisition_channel"] == "campaign").all()


def test_fleet_carries_orders_from_the_switch_day():
    w = build_world(SHORT)
    d = w["kitchen.deliveries"].merge(w["kitchen.orders"][["order_id", "ordered_at"]], on="order_id")
    day = d["ordered_at"].dt.tz_convert(LOCAL_TZ).dt.date
    assert set(d.loc[day >= date(2026, 12, 6), "courier_type"]) == {"fleet"}
    assert set(d.loc[day < date(2026, 12, 6), "courier_type"]) == {"third_party"}


def test_orders_carry_a_fake_phone_that_repeats():
    phones = build_world(SHORT)["kitchen.orders"]["customer_phone"]
    assert phones.str.fullmatch(r"09\d{8}").all() and phones.duplicated().any()
