import json
import smtplib
from datetime import date
from types import SimpleNamespace

import daily_report
import pytest
import requests
import sf
from daily_report import build_context, chat_card, deliver, is_ready, render_html
from ledger import SendLedger

AS_OF = date(2026, 12, 1)
FRAMES = daily_report.read_fixture()


class FakeSMTP:
    fail_next = False
    mails = []

    def __init__(self, host, port):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *error):
        pass

    def starttls(self):
        pass

    def login(self, user, password):
        pass

    def send_message(self, message):
        if FakeSMTP.fail_next:
            FakeSMTP.fail_next = False
            raise smtplib.SMTPException("the server hung up")
        self.mails.append(message)


@pytest.fixture
def report_env(monkeypatch):
    posts, mails = [], []
    for name, value in {"SLACK_WEBHOOK_URL": "https://chat.example.invalid/hook", "SMTP_HOST": "smtp.example.invalid",
                        "SMTP_USER": "report@example.invalid", "SMTP_PASSWORD": "placeholder",
                        "REPORT_RECIPIENTS": "reader@example.invalid"}.items():
        monkeypatch.setenv(name, value)

    def post(url, **request):
        posts.append((url, request))
        return SimpleNamespace(raise_for_status=lambda: None)

    monkeypatch.setattr(daily_report.requests, "post", post)
    monkeypatch.setattr(daily_report.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(FakeSMTP, "mails", mails)
    monkeypatch.setattr(FakeSMTP, "fail_next", False)
    return posts, mails


def test_report_renders_every_section():
    ctx = build_context(FRAMES, AS_OF)
    html = render_html(ctx)
    assert "Platform daily" in html and "Kitchens, last 7 days" in html
    assert [f["label"] for f in ctx["flows"]] == ["Cash in", "Cash out", "Net flow"]
    assert abs(ctx["deposit_conversion"] - 0.24) < 1e-9
    assert abs(ctx["kitchen"]["cancel_rate"] - 0.04) < 1e-9


def test_the_first_block_is_net_revenue_against_target_per_kitchen():
    context = build_context(FRAMES, AS_OF)
    kitchens = {row["kitchen_id"]: row for row in context["revenue"]["kitchens"]}
    assert context["revenue"]["through"] == "2026-12-01"
    assert list(kitchens) == ["K01", "K02", "K03", "K04", "K05", "All kitchens"]
    assert (kitchens["K02"]["net_revenue"], kitchens["K02"]["target_to_date"]) == (4_000_000, 4_000_000)
    assert abs(kitchens["K02"]["attainment"] - 1) < 1e-9 and abs(kitchens["All kitchens"]["attainment"] - 157 / 160) < 1e-9
    html = render_html(context)
    assert html.index("Net revenue against target") < html.index("Savings balance") and "98.1%" in html


def test_the_email_carries_its_styles_inline():
    html = render_html(build_context(FRAMES, AS_OF))
    assert "<style" not in html and "<link" not in html and 'style="' in html


def test_chat_card_is_one_summary_block():
    card = chat_card(build_context(FRAMES, AS_OF))
    assert set(card) == {"text"} and card["text"].startswith("*Savings 2026-12-01*")


def test_report_waits_for_late_data():
    late = {**FRAMES, "savings": FRAMES["savings"].iloc[:-1]}
    late_targets = {**FRAMES, "targets": FRAMES["targets"].assign(days_elapsed=0)}
    assert is_ready(FRAMES, AS_OF) and not is_ready(late, AS_OF) and not is_ready(late_targets, AS_OF)


def test_a_report_without_an_as_of_is_refused(monkeypatch, capsys):
    monkeypatch.setattr(daily_report, "fetch", lambda *args: pytest.fail("reached the warehouse"))
    with pytest.raises(SystemExit):
        daily_report.main([])
    assert "required: --as-of" in capsys.readouterr().err


def test_the_report_reads_gold_on_snowflake(monkeypatch):
    monkeypatch.setenv("DW_DATABASE", "ANALYTICS_DEV")
    monkeypatch.setattr(sf, "connect", lambda: "connection")
    monkeypatch.setattr(sf, "frame", lambda conn, sql: (conn, sql))
    read = daily_report.fetch("dbt_dev_gold", AS_OF)
    assert read["funnel"] == ("connection", "select * from ANALYTICS_DEV.dbt_dev_gold.fct_deposit_funnel_daily "
                                            "where date_day between '2026-11-01' and '2026-12-01'")
    assert read["targets"] == ("connection", "select * from ANALYTICS_DEV.dbt_dev_gold.agg_kitchen_target_monthly where month = '2026-12-01'")
    assert set(read) == {"savings", "kitchen", "funnel", "targets"}


def test_deliver_twice_sends_each_channel_once(tmp_path, monkeypatch, report_env):
    posts, mails = report_env
    ledger = SendLedger(str(tmp_path))
    assert deliver("<p>x</p>", {"text": "x"}, date(2026, 12, 1), ledger) == ["chat", "email"]
    assert deliver("<p>x</p>", {"text": "x"}, date(2026, 12, 1), ledger) == []
    assert len(posts) == 1 and len(mails) == 1


def test_retry_after_an_email_failure_sends_only_the_email(tmp_path, monkeypatch, report_env):
    posts, mails = report_env
    FakeSMTP.fail_next = True
    ledger = SendLedger(str(tmp_path))
    with pytest.raises(smtplib.SMTPException):
        deliver("<p>x</p>", {"text": "x"}, date(2026, 12, 1), ledger)
    assert deliver("<p>x</p>", {"text": "x"}, date(2026, 12, 1), ledger) == ["email"]
    assert len(posts) == 1 and len(mails) == 1


def test_a_ledger_entry_is_written_once(tmp_path):
    ledger = SendLedger(str(tmp_path))
    ledger.record(date(2026, 12, 1), "chat", "abc")
    path = tmp_path / "2026-12-01" / "chat.json"
    first = path.read_bytes()
    entry = json.loads(first)
    assert set(entry) == {"as_of", "channel", "digest", "sent_at"} and entry["sent_at"].endswith("+00:00")
    assert (entry["as_of"], entry["channel"], entry["digest"]) == ("2026-12-01", "chat", "abc")
    with pytest.raises(FileExistsError):
        ledger.record(date(2026, 12, 1), "chat", "def")
    assert path.read_bytes() == first and not ledger.sent(date(2026, 12, 2), "chat")


def test_a_refused_chat_card_does_not_print_the_webhook(tmp_path, monkeypatch, report_env):
    refused = requests.Response()
    refused.status_code, refused.url = 404, "https://chat.example.invalid/hook"
    monkeypatch.setattr(daily_report.requests, "post", lambda url, **request: refused)
    with pytest.raises(RuntimeError, match="HTTPError, status 404") as error:
        deliver("<p>x</p>", {"text": "x"}, date(2026, 12, 1), SendLedger(str(tmp_path)))
    assert "example.invalid" not in str(error.value) and error.value.__suppress_context__
    assert not any(tmp_path.iterdir())


def test_dry_run_sends_nothing_and_records_nothing(tmp_path, report_env, monkeypatch, capsys):
    posts, mails = report_env
    monkeypatch.setenv("PLATFORM_LEDGER_ROOT", str(tmp_path))
    assert daily_report.main(["--as-of", "2026-12-01", "--mode", "dry-run", "--frames", "fixture"]) == 0
    assert posts == [] and mails == [] and not any(tmp_path.iterdir())
    printed = capsys.readouterr().out
    assert "*Savings 2026-12-01*" in printed and "would send chat, email" in printed


def test_a_second_run_in_send_mode_sends_nothing_new(tmp_path, report_env, monkeypatch, capsys):
    posts, mails = report_env
    monkeypatch.setenv("PLATFORM_LEDGER_ROOT", str(tmp_path))
    monkeypatch.setenv("REPORT_MODE", "send")
    for _ in range(2):
        assert daily_report.main(["--as-of", "2026-12-01", "--frames", "fixture"]) == 0
    assert capsys.readouterr().out.splitlines() == ["sent for 2026-12-01: chat, email", "sent for 2026-12-01: nothing"]
    assert len(posts) == 1 and len(mails) == 1


def test_a_report_on_late_data_returns_1_and_sends_nothing(tmp_path, report_env, monkeypatch, capsys):
    monkeypatch.setenv("PLATFORM_LEDGER_ROOT", str(tmp_path))
    assert daily_report.main(["--as-of", "2026-12-02", "--mode", "send", "--frames", "fixture"]) == 1
    assert capsys.readouterr().out == "report not made: gold is not loaded through 2026-12-02\n"
    assert report_env == ([], [])


def test_a_mistyped_report_mode_is_refused(monkeypatch, capsys):
    monkeypatch.setenv("REPORT_MODE", "sent")
    with pytest.raises(SystemExit):
        daily_report.main(["--as-of", "2026-12-01", "--frames", "fixture"])
    assert "REPORT_MODE is sent, and it takes dry-run or send" in capsys.readouterr().err
