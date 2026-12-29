import argparse
import json
import os
import smtplib
import sys
from datetime import date, timedelta
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from hashlib import sha256
from pathlib import Path

import pandas as pd
import requests
from expected_value import expected_difference, expected_value
from jinja2 import Environment, FileSystemLoader
from ledger import SendLedger

sys.path.append(str(Path(__file__).resolve().parents[1] / "tools"))

import sf

HERE = Path(__file__).parent
OUT = HERE / "out"
MODES = ["dry-run", "send"]
CHANNELS = {"chat": "SLACK_WEBHOOK_URL", "email": "SMTP_HOST"}


def fetch(gold, as_of):
    conn = sf.connect()
    schema = f"{os.environ.get('DW_DATABASE', 'ANALYTICS')}.{gold}"
    start = as_of - timedelta(days=200)
    q = {
        "savings": f"select * from {schema}.fct_savings_daily where date_day between '{start}' and '{as_of}' order by date_day",
        "kitchen": f"select * from {schema}.agg_kitchen_daily where date_day between '{as_of - timedelta(days=60)}' and '{as_of}' order by date_day",
        "funnel": f"select * from {schema}.fct_deposit_funnel_daily where date_day between '{as_of - timedelta(days=30)}' and '{as_of}'",
        "targets": "select kitchen_id, net_revenue, target_net_revenue, days_elapsed, days_in_month "
                   f"from {schema}.agg_kitchen_target_monthly where month = '{as_of.replace(day=1)}'",
        "waiting": f"select count(*) as waiting_orders from {schema}.fct_orders where is_completed and delivery_minutes is null "
                   f"and order_date between '{as_of - timedelta(days=6)}' and '{as_of}'",
    }
    return {k: sf.frame(conn, sql) for k, sql in q.items()}


def read_fixture():
    return {path.stem: pd.read_csv(path) for path in (HERE / "fixtures").glob("*.csv")}


def is_ready(frames, as_of):
    daily = [frames[name] for name in ("savings", "kitchen", "funnel")]
    loaded = all(not df.empty and pd.to_datetime(df["date_day"]).max().date() >= as_of for df in daily)
    return loaded and frames["targets"]["days_elapsed"].max() >= as_of.day


def pct(a, b):
    return None if not b else a / b - 1


def waiting_note(orders):
    if orders:
        return (f"Completed orders of these 7 days without a delivery yet: {orders:,}. "
                "The on-time rate and the delivery time can still change.")


def build_context(frames, as_of):
    columns = ["net_revenue", "target_net_revenue", "days_elapsed", "days_in_month"]
    targets = frames["targets"].set_index("kitchen_id")[columns].apply(pd.to_numeric)
    targets["target_to_date"] = targets["target_net_revenue"] * targets["days_elapsed"] / targets["days_in_month"]
    kitchens = targets.groupby("kitchen_id")[["net_revenue", "target_to_date"]].sum()
    kitchens.loc["All kitchens"] = kitchens.sum()
    kitchens["attainment"] = kitchens["net_revenue"] / kitchens["target_to_date"]
    s = frames["savings"].assign(date_day=lambda d: pd.to_datetime(d["date_day"])).set_index("date_day").sort_index()
    s = s.apply(pd.to_numeric, errors="coerce")
    today, week_ago = s.loc[pd.Timestamp(as_of)], s.loc[pd.Timestamp(as_of - timedelta(days=7))]
    cash_in = expected_value(s["cash_in_amount"], as_of)
    cash_out = expected_value(s["cash_out_amount"], as_of)
    net = expected_difference(cash_in, cash_out)
    flows = []
    for label, ev, ratio in (("Cash in", cash_in, True), ("Cash out", cash_out, True), ("Net flow", net, False)):
        last = ev.iloc[-1]
        flows.append({"label": label, "actual": last["actual"], "expected": last["expected"],
                      "gap": pct(last["actual"], last["expected"]) if ratio else None, "verdict": last["verdict"]})
    k = frames["kitchen"]
    k = k[(k["kitchen_id"] == "all") & (k["platform"] == "all")].assign(date_day=lambda d: pd.to_datetime(d["date_day"])).set_index("date_day")
    k = k.apply(pd.to_numeric, errors="coerce")
    last7 = k.loc[pd.Timestamp(as_of - timedelta(days=6)):pd.Timestamp(as_of)].sum()
    prev7 = k.loc[pd.Timestamp(as_of - timedelta(days=13)):pd.Timestamp(as_of - timedelta(days=7))].sum()
    f = frames["funnel"].assign(date_day=lambda d: pd.to_datetime(d["date_day"])).set_index("date_day").loc[pd.Timestamp(as_of)]
    return {
        "as_of": as_of.isoformat(),
        "revenue": {"through": as_of.replace(day=int(targets["days_elapsed"].max())).isoformat(), "kitchens": kitchens.reset_index().to_dict("records")},
        "balance": {"value": today["aum_end"], "vs_week": pct(today["aum_end"], week_ago["aum_end"])},
        "funded": {"value": int(today["funded_accounts"]), "new": int(today["new_funded_accounts"]), "churned": int(today["churned_accounts"])},
        "flows": flows,
        "deposit_conversion": f["users_deposited"] / f["users_opened"] if f["users_opened"] else None,
        "kitchen": {
            "orders": int(last7["orders"]),
            "orders_vs_prev": pct(last7["orders"], prev7["orders"]),
            "on_time_rate": last7["on_time_orders"] / last7["completed_orders"],
            "on_time_prev": prev7["on_time_orders"] / prev7["completed_orders"],
            "cancel_rate": 1 - last7["completed_orders"] / last7["orders"],
            "avg_delivery_minutes": last7["delivery_minutes_sum"] / last7["completed_orders"],
            "avg_rating": last7["rating_sum"] / last7["rating_count"],
            "waiting_note": waiting_note(int(frames["waiting"]["waiting_orders"].iloc[0])),
        },
    }


def render_html(ctx):
    env = Environment(loader=FileSystemLoader(HERE / "templates"), autoescape=True)
    env.filters["money"] = lambda v: f"{v / 1e9:,.2f}B" if abs(v) >= 1e9 else f"{v / 1e6:,.1f}M"
    env.filters["signed_pct"] = lambda v: "n/a" if v is None else f"{v:+.1%}"
    return env.get_template("daily_report.html").render(**ctx)


def chat_card(ctx):
    flags = [f"{f['label']} is {f['verdict']} expected" for f in ctx["flows"] if f["verdict"] != "normal"]
    k = ctx["kitchen"]
    lines = [
        f"*Savings {ctx['as_of']}*  balance {ctx['balance']['value'] / 1e9:,.2f}B ({ctx['balance']['vs_week']:+.1%} w/w), "
        f"funded {ctx['funded']['value']:,} (+{ctx['funded']['new']} new, -{ctx['funded']['churned']} churned)",
        f"*Kitchens, last 7 days*  {k['orders']:,} orders ({k['orders_vs_prev']:+.1%}), on time {k['on_time_rate']:.1%} "
        f"({(k['on_time_rate'] - k['on_time_prev']) * 100:+.1f} pts), cancelled {k['cancel_rate']:.1%}",
    ]
    if k["waiting_note"]:
        lines.append(k["waiting_note"])
    if flags:
        lines.append("Watch: " + "; ".join(flags))
    return {"text": "\n".join(lines)}


def pending(as_of, ledger):
    return [channel for channel, setting in CHANNELS.items() if os.environ.get(setting) and not ledger.sent(as_of, channel)]


def send_chat(body):
    try:
        requests.post(os.environ["SLACK_WEBHOOK_URL"], data=body, headers={"Content-Type": "application/json"}, timeout=10).raise_for_status()
    except requests.RequestException as error:
        status = getattr(error.response, "status_code", "none")
        raise RuntimeError(f"the chat card was not sent: {type(error).__name__}, status {status}") from None


def send_email(html, as_of):
    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"Platform daily, {as_of}"
    msg["From"] = os.environ["SMTP_USER"]
    msg["To"] = os.environ["REPORT_RECIPIENTS"]
    msg.attach(MIMEText(html, "html", "utf-8"))
    with smtplib.SMTP(os.environ["SMTP_HOST"], int(os.environ.get("SMTP_PORT") or 587)) as s:
        s.starttls()
        s.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
        return s.send_message(msg)


def deliver(html: str, card: dict, as_of: date, ledger: SendLedger) -> list[str]:
    channels = pending(as_of, ledger)
    try:
        if "chat" in channels:
            body = json.dumps(card)
            send_chat(body)
            ledger.record(as_of, "chat", sha256(body.encode()).hexdigest())
    finally:
        if "email" in channels:
            refused = send_email(html, as_of)
            ledger.record(as_of, "email", sha256(html.encode()).hexdigest())
            if refused:
                raise smtplib.SMTPException(f"the mail server refused {len(refused)} of the recipients")
    return channels


def main(argv=None):
    parser = argparse.ArgumentParser(description="Renders the daily report for one as-of day and sends it by chat and email.")
    parser.add_argument("--as-of", type=date.fromisoformat, required=True)
    parser.add_argument("--mode", choices=MODES, default=os.environ.get("REPORT_MODE") or "dry-run",
                        help="dry-run writes the HTML and sends nothing; the default is REPORT_MODE, or dry-run without it")
    parser.add_argument("--frames", choices=["warehouse", "fixture"], default="warehouse", help="fixture reads report/fixtures, for 2026-12-01")
    parser.add_argument("--gold-dataset", default=os.environ.get("GOLD_DATASET") or "gold")
    args = parser.parse_args(argv)
    if args.mode not in MODES:
        parser.error(f"REPORT_MODE is {args.mode}, and it takes {' or '.join(MODES)}")
    if args.mode == "send":
        if args.frames == "fixture":
            parser.error("--frames fixture holds made-up numbers and takes --mode dry-run only")
        missing = {channel: setting for channel, setting in CHANNELS.items() if not os.environ.get(setting)}
        for channel, setting in missing.items():
            print(f"{channel} is not configured: {setting} is not set")
        if missing == CHANNELS:
            print("report not sent: no channel is configured")
            return 1

    frames = read_fixture() if args.frames == "fixture" else fetch(args.gold_dataset, args.as_of)
    if not is_ready(frames, args.as_of):
        print(f"report not made: gold is not loaded through {args.as_of}")
        return 1
    context = build_context(frames, args.as_of)
    html, card = render_html(context), chat_card(context)
    ledger = SendLedger(os.environ.get("PLATFORM_LEDGER_ROOT") or str(OUT / "ledger"))
    if args.mode == "send":
        print(f"sent for {args.as_of}: {', '.join(deliver(html, card, args.as_of, ledger)) or 'nothing'}")
        return 0
    OUT.mkdir(exist_ok=True)
    path = OUT / f"{args.as_of}.html"
    path.write_text(html, encoding="utf-8")
    print(card["text"])
    print(f"dry-run for {args.as_of}: wrote {path}; would send {', '.join(pending(args.as_of, ledger)) or 'nothing'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
