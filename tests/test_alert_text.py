from pathlib import Path

from alert_text import for_slack, is_last_try, recovered, recovery_reason, run_failed, stopped_by, task_failed
from platform_tasks import FLAGS, dependencies, steps_for

ROOT = Path(__file__).resolve().parents[1]
LOG = "https://airflow.invalid/log"
RUN = "https://airflow.invalid/run"


def test_a_failed_task_message_names_what_did_not_run():
    text = task_failed("platform_daily", "load_raw", 3, ValueError("no partition for 2026-12-01\nmore"), ["dbt_build", "golden_eval"], LOG)
    assert text.splitlines()[:3] == [
        "*platform_daily.load_raw* failed (try 3)", "`ValueError: no partition for 2026-12-01`", "Not run: dbt_build, golden_eval"]
    assert LOG in text and "docs/alerts.md#task-failed" in text


def test_a_failed_task_with_nothing_downstream_has_no_not_run_line():
    text = task_failed("platform_daily", "ping", 1, None, [], LOG)
    assert "Not run" not in text and text.splitlines()[1] == "no error passed"


def test_a_long_error_is_cut_to_200_characters():
    assert task_failed("platform_daily", "ping", 3, ValueError("x" * 500), [], LOG).splitlines()[1] == f"`ValueError: {'x' * 188}`"


def test_only_the_last_try_alerts():
    assert [is_last_try(number, retries=2) for number in (1, 2, 3)] == [False, False, True]


def test_a_run_that_timed_out_says_so_in_words():
    assert "the run passed its timeout" in run_failed("platform_daily", "timed_out", RUN)
    assert "a_new_reason" in run_failed("platform_daily", "a_new_reason", RUN)


def test_a_success_is_news_only_after_a_failure_or_a_rerun():
    assert recovery_reason("failed", False) == "the run before it failed"
    assert recovery_reason("success", True) == "after a rerun"
    assert recovery_reason("success", False) is None and recovery_reason(None, False) is None


def test_every_message_links_to_a_section_of_the_guide():
    headings = {line.removeprefix("## ") for line in (ROOT / "docs" / "alerts.md").read_text(encoding="utf-8").splitlines()}
    texts = [task_failed("platform_daily", "ping", 3, None, [], LOG), run_failed("platform_daily", "timed_out", RUN),
             recovered("platform_daily", "after a rerun", RUN)]
    assert [text.rsplit("#", 1)[1] for text in texts] == ["task-failed", "run-failed", "recovered"]
    assert {"task-failed", "run-failed", "recovered", "missed-run"} <= headings


def test_the_tasks_a_failure_stops_follow_what_each_task_waits_for(monkeypatch):
    monkeypatch.setitem(FLAGS, "MARKET_FEEDS", True)
    waits = dependencies(steps_for("platform_daily", "prod", None))
    assert stopped_by("fetch_market", waits) == []
    assert stopped_by("fetch_ops", waits) == [task_id for task_id in waits if task_id != "fetch_ops"]
    assert stopped_by("golden_eval", waits) == ["daily_report", "ping"]
    assert stopped_by("ping", waits) == []


def test_a_soft_first_task_stops_nothing():
    assert stopped_by("feed", {"feed": ([], "all_success"), "load": (["feed"], "all_done")}) == []


def test_the_control_characters_of_slack_are_escaped_and_the_bold_stays():
    assert for_slack("*a.b* failed\n`KeyError: <!channel> & 'x'`") == "*a.b* failed\n`KeyError: &lt;!channel&gt; &amp; 'x'`"
