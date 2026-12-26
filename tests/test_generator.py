from datetime import date, timedelta
from pathlib import Path

import pandas as pd
from conftest import SHORT

import generator
from generator import LOCAL_TZ, PRIMARY_KEYS, TABLES, build_world, slice_window
from story import load_story


def test_story_file_holds_the_committed_dates():
    s = load_story()
    assert (s.seed, s.history_start, s.horizon_end) == (7, date(2026, 6, 1), date(2027, 2, 28))
    assert s.rate_cut == date(2026, 10, 20) and s.campaign == (date(2026, 11, 9), date(2026, 11, 15))
    assert s.fleet_switch == date(2026, 10, 5) and s.kitchen_open_offsets == (-300, -200, -60, 0, 50)


def test_world_is_deterministic():
    a, b = build_world.__wrapped__(SHORT), build_world.__wrapped__(SHORT)
    for name in TABLES:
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
    assert phones.str.fullmatch(r"00\d{8}").all() and phones.duplicated().any()


def test_window_holds_only_its_days():
    part = slice_window(build_world(SHORT), date(2026, 12, 1), date(2026, 12, 2))
    day = part["kitchen.orders"]["ordered_at"].dt.tz_convert(LOCAL_TZ).dt.date
    assert set(day) == {date(2026, 12, 2)}


def test_consecutive_windows_rebuild_the_state():
    w = build_world(SHORT)
    state = slice_window(w, None, date(2026, 12, 5))
    pieces = [slice_window(w, None, date(2026, 12, 3)), slice_window(w, date(2026, 12, 3), date(2026, 12, 5))]
    for name in TABLES:
        keys = PRIMARY_KEYS[name]
        joined = pd.concat([p[name] for p in pieces]).sort_values(keys).reset_index(drop=True)
        pd.testing.assert_frame_equal(joined, state[name].sort_values(keys).reset_index(drop=True))


def test_a_row_before_seven_local_belongs_to_its_local_day():
    w = build_world(SHORT)
    ev = w["app.events"]
    early = ev[ev["event_ts"].dt.tz_convert(LOCAL_TZ).dt.hour < 7].iloc[0]
    local_day = early.event_ts.tz_convert(LOCAL_TZ).date()
    assert early.event_ts.tz_convert("UTC").date() == local_day - timedelta(days=1)
    assert early.event_id in set(slice_window(w, local_day - timedelta(days=1), local_day)["app.events"]["event_id"])


def test_aggregator_b_deliveries_arrive_the_next_day():
    w, day = build_world(SHORT), date(2026, 12, 2)
    today = slice_window(w, day - timedelta(days=1), day)
    o = today["kitchen.orders"]
    late = set(o.loc[(o["platform"] == "aggregator_b") & (o["status"] == "completed"), "order_id"])
    assert late and not late & set(today["kitchen.deliveries"]["order_id"])
    assert late <= set(slice_window(w, day, day + timedelta(days=1))["kitchen.deliveries"]["order_id"])
    on_time = set(o.loc[(o["platform"] != "aggregator_b") & (o["status"] == "completed"), "order_id"])
    assert on_time and on_time <= set(today["kitchen.deliveries"]["order_id"])


def test_targets_cover_each_open_kitchen_platform_and_month():
    t = build_world(SHORT)["targets.monthly"]
    assert list(t.columns) == ["month", "kitchen_id", "platform", "target_orders", "target_net_revenue"]
    assert not t.duplicated(["month", "kitchen_id", "platform"]).any()
    dec = t[t["month"] == date(2026, 12, 1)]
    assert len(dec) == 15 and set(dec["platform"]) == {"own_app", "aggregator_a", "aggregator_b"}
    assert (dec["target_orders"] > 0).all() and (dec["target_net_revenue"] % 1000 == 0).all()
    assert set(t.loc[t["month"] == date(2026, 11, 1), "kitchen_id"]) == {"K01", "K02", "K03"}
