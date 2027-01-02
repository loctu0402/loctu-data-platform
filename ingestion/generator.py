from datetime import date, timedelta
from functools import lru_cache

import numpy as np
import pandas as pd

from story import Story

LOCAL_TZ = "Asia/Ho_Chi_Minh"
PHONE_POOL = 40000
PLATFORMS = ("own_app", "aggregator_a", "aggregator_b")
PLATFORM_SHARE = (0.35, 0.40, 0.25)
BRANDS = ("bowl_house", "grill_lab", "green_kitchen", "noodle_bar")
BRAND_SHARE = (0.34, 0.28, 0.22, 0.16)
DEMAND_LEVEL = (1.35, 1.15, 1.00, 0.85, 0.65)

TABLES = (
    "wallet.accounts",
    "wallet.transactions",
    "wallet.daily_rates",
    "kitchen.kitchens",
    "kitchen.orders",
    "kitchen.deliveries",
    "app.events",
    "targets.monthly",
)

PRIMARY_KEYS = {
    "wallet.accounts": ["account_id"],
    "wallet.transactions": ["txn_id"],
    "wallet.daily_rates": ["rate_date"],
    "kitchen.kitchens": ["kitchen_id"],
    "kitchen.orders": ["order_id"],
    "kitchen.deliveries": ["order_id"],
    "app.events": ["event_id"],
    "targets.monthly": ["month", "kitchen_id", "platform"],
}


def calendar(story):
    return pd.date_range(story.history_start, story.horizon_end, freq="D")


def ts(day, minutes):
    return (day + timedelta(minutes=int(minutes))).tz_localize(LOCAL_TZ).tz_convert("UTC")


def wallet(story, rng):
    campaign = story.campaign
    signups, acc_id = [], 0
    for day in calendar(story):
        base = (18 + 6 * (day.weekday() < 5)) * (3.2 if campaign[0] <= day.date() <= campaign[1] else 1)
        for _ in range(rng.poisson(base)):
            acc_id += 1
            in_campaign = campaign[0] <= day.date() <= campaign[1]
            signups.append({
                "account_id": f"A{acc_id:06d}",
                "user_id": f"U{rng.integers(1, 400000):06d}",
                "opened_at": ts(day, rng.integers(0, 1440)),
                "acquisition_channel": "campaign" if in_campaign else rng.choice(["app_home", "referral", "campaign", "partner_bank"], p=[0.5, 0.2, 0.2, 0.1]),
                "segment": rng.choice(["mass", "affluent", "student"], p=[0.7, 0.1, 0.2]),
            })
    accounts = pd.DataFrame(signups)

    rows, txn = [], 0
    channels = ["bank_transfer", "wallet_balance", "linked_card", "virtual_account"]
    for a in accounts.itertuples():
        balance = 0.0
        open_day = a.opened_at.tz_convert(LOCAL_TZ).tz_localize(None).normalize()
        affinity = {"affluent": 4.0, "mass": 1.0, "student": 0.4}[a.segment]
        leave_day = open_day + timedelta(days=int(rng.exponential(220)))
        for day in pd.date_range(open_day, story.horizon_end, freq="D"):
            if day > leave_day:
                if balance > 0:
                    txn += 1
                    rows.append((f"T{txn:08d}", a.account_id, "cash_out", round(balance, 2), rng.choice(channels[:3]), "success", ts(day, 600)))
                break
            payday = day.day in (1, 2, 3, 15, 16)
            p_in = 0.06 * (2.2 if payday else 1.0) * (1.3 if day.weekday() < 5 else 0.8)
            if day == open_day or rng.random() < p_in:
                amount = float(np.round(rng.lognormal(13.2, 0.9) * affinity / 1000) * 1000)
                status = "success" if rng.random() > 0.03 else "failed"
                txn += 1
                rows.append((f"T{txn:08d}", a.account_id, "cash_in", amount, rng.choice(channels, p=[0.45, 0.3, 0.15, 0.1]), status, ts(day, rng.integers(360, 1380))))
                if status == "success":
                    balance += amount
            after_cut = 0 <= (day.date() - story.rate_cut).days < 21
            if balance > 0 and rng.random() < 0.035 * (2.6 if after_cut else 1.0):
                amount = float(min(balance, np.round(balance * rng.uniform(0.2, 1.0) / 1000) * 1000))
                if amount > 0:
                    txn += 1
                    rows.append((f"T{txn:08d}", a.account_id, "cash_out", amount, rng.choice(channels[:3]), "success", ts(day, rng.integers(360, 1380))))
                    balance -= amount
            if balance > 0:
                interest = round(balance * (0.045 if day.date() < story.rate_cut else 0.038) / 365, 2)
                if interest >= 1:
                    txn += 1
                    rows.append((f"T{txn:08d}", a.account_id, "interest", interest, "system", "success", ts(day, 1439)))
                    balance += interest
    transactions = pd.DataFrame(rows, columns=["txn_id", "account_id", "txn_type", "amount", "channel", "status", "created_at"])
    days = calendar(story).date
    rates = pd.DataFrame({"rate_date": days, "annual_rate": np.where(days < story.rate_cut, 0.045, 0.038)})
    return accounts, transactions, rates


def app_events(story, rng):
    rows, eid = [], 0
    for day in calendar(story):
        for user in rng.integers(1, 400000, rng.poisson(900 * (1.25 if day.weekday() < 5 else 0.9))):
            minute = rng.integers(300, 1400)
            steps = ["open_savings_tab"]
            if rng.random() < 0.42:
                steps.append("start_deposit")
                if rng.random() < 0.58:
                    steps.append("deposit_success")
            for i, name in enumerate(steps):
                eid += 1
                rows.append((f"E{eid:09d}", f"U{user:06d}", name, ts(day, minute) + timedelta(seconds=45 * i)))
    return pd.DataFrame(rows, columns=["event_id", "user_id", "event_name", "event_ts"])


def kitchen(story, rng):
    kitchens = pd.DataFrame({
        "kitchen_id": [f"K{i:02d}" for i in range(1, 6)],
        "city_zone": ["north", "central", "east", "west", "south"],
        "opened_on": [story.history_start + timedelta(days=offset) for offset in story.kitchen_open_offsets],
    })
    hours = [11, 12, 13, 15, 18, 19, 20, 21]
    weights = [0.12, 0.2, 0.1, 0.04, 0.14, 0.2, 0.14, 0.06]
    orders, deliveries, oid = [], [], 0
    days = calendar(story)
    for day, growth in zip(days, np.linspace(0.9, 1.1, len(days))):
        busy = (1.35 if day.weekday() >= 5 else 1.0) * (1.5 if day.date() in story.holidays else 1.0)
        for k in kitchens.itertuples():
            if day.date() < k.opened_on:
                continue
            brand_share = np.roll(BRAND_SHARE, k.Index)
            for _ in range(rng.poisson(120 * DEMAND_LEVEL[k.Index] * growth * busy)):
                oid += 1
                ordered = ts(day, int(rng.choice(hours, p=weights)) * 60 + rng.integers(0, 60))
                subtotal = float(np.round(rng.lognormal(12.1, 0.35) / 1000) * 1000)
                cancelled = rng.random() < 0.04
                orders.append((f"O{oid:08d}", k.kitchen_id, rng.choice(BRANDS, p=brand_share),
                               rng.choice(["own_app", "aggregator_a", "aggregator_b"], p=[0.35, 0.4, 0.25]), ordered, subtotal,
                               float(round(subtotal * rng.choice([0, 0, 0.1, 0.2]), -3)), "cancelled" if cancelled else "completed"))
                if not cancelled:
                    fleet = day.date() >= story.fleet_switch
                    picked = ordered + timedelta(minutes=float(rng.gamma(4, 3.2)))
                    deliveries.append((f"O{oid:08d}", "fleet" if fleet else "third_party", picked,
                                       picked + timedelta(minutes=float(rng.gamma(5, 3.4 if fleet else 4.3))),
                                       round(float(rng.gamma(3, 1.4)), 1), int(np.clip(round(rng.normal(4.4 if fleet else 4.1, 0.7)), 1, 5))))
    orders = pd.DataFrame(orders, columns=["order_id", "kitchen_id", "brand", "platform", "ordered_at", "subtotal", "discount", "status"])
    deliveries = pd.DataFrame(deliveries, columns=["order_id", "courier_type", "picked_up_at", "delivered_at", "distance_km", "rating"])
    return kitchens, orders, deliveries


def add_phones(story, orders):
    rng = np.random.default_rng([story.seed, 1])
    pool = rng.choice(10**8, PHONE_POOL, replace=False)
    numbers = np.array([f"00{n:08d}" for n in pool])
    picked = numbers[rng.integers(0, PHONE_POOL, len(orders))]
    return orders.assign(customer_phone=pd.Series(picked, index=orders.index, dtype="string"))


def targets(story, kitchens, rng):
    rows = []
    for month in pd.date_range(story.history_start.replace(day=1), story.horizon_end, freq="MS"):
        first = month.date()
        for k in kitchens.itertuples():
            if first < k.opened_on:
                continue
            for platform, share in zip(PLATFORMS, PLATFORM_SHARE):
                orders = round(132 * DEMAND_LEVEL[k.Index] * month.days_in_month * share * rng.uniform(1.02, 1.10))
                rows.append((first, k.kitchen_id, platform, orders, round(orders * 190000, -3)))
    frame = pd.DataFrame(rows, columns=["month", "kitchen_id", "platform", "target_orders", "target_net_revenue"])
    return frame.astype({"target_orders": "int64", "target_net_revenue": "int64"})


def local_day(stamps):
    return stamps.dt.tz_convert(LOCAL_TZ).dt.date


def visible_day(name, frame, world):
    if name == "wallet.accounts":
        return local_day(frame["opened_at"])
    if name == "wallet.transactions":
        return local_day(frame["created_at"])
    if name == "wallet.daily_rates":
        return frame["rate_date"]
    if name == "kitchen.kitchens":
        return frame["opened_on"]
    if name == "kitchen.orders":
        return local_day(frame["ordered_at"])
    if name == "kitchen.deliveries":
        platform = frame["order_id"].map(world["kitchen.orders"].set_index("order_id")["platform"])
        delay = pd.to_timedelta(np.where(platform == "aggregator_b", 1, 0), unit="D")
        return (frame["delivered_at"].dt.tz_convert(LOCAL_TZ) + delay).dt.date
    if name == "app.events":
        return local_day(frame["event_ts"])
    return frame["month"]


def slice_window(world, after, through):
    result = {}
    for name in TABLES:
        frame = world[name]
        day = visible_day(name, frame, world)
        keep = day <= through
        if after is not None:
            keep &= day > after
        result[name] = frame[keep]
    return result


@lru_cache(maxsize=None)
def build_world(story: Story) -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(story.seed)
    accounts, transactions, rates = wallet(story, rng)
    kitchens, orders, deliveries = kitchen(story, rng)
    events = app_events(story, rng)
    return {
        "wallet.accounts": accounts,
        "wallet.transactions": transactions,
        "wallet.daily_rates": rates,
        "kitchen.kitchens": kitchens,
        "kitchen.orders": add_phones(story, orders),
        "kitchen.deliveries": deliveries,
        "app.events": events,
        "targets.monthly": targets(story, kitchens, rng),
    }
