from pathlib import Path

from platform_tasks import CHAINS, FLAGS, NO_AS_OF, Step, dependencies, steps_for

DAGS = Path(__file__).resolve().parents[1] / "airflow" / "dags"


def test_the_daily_chain_is_in_the_designed_order():
    assert [step.task_id for step in CHAINS["platform_daily"]] == [
        "fetch_ops", "fetch_market", "sync_kitchen", "load_raw", "schema_notice", "source_freshness",
        "dbt_build", "golden_eval", "daily_report", "parity", "ping"]


def test_every_platform_step_takes_the_as_of():
    for dag, steps in CHAINS.items():
        for step in steps:
            if dag not in NO_AS_OF and step.task_id != "ping":
                assert "as_of(logical_date | default(none)) }}" in step.command, f"{dag}.{step.task_id}"


def test_only_the_simulators_write_to_a_source():
    for dag, steps in CHAINS.items():
        for step in steps:
            assert ("generate.py" in step.command) == dag.startswith("simulator"), f"{dag}.{step.task_id}"


def test_an_outside_feed_cannot_stop_the_run_and_the_sheet_can():
    by_id = {step.task_id: step for step in CHAINS["platform_daily"]}
    assert by_id["fetch_market"].soft and by_id["fetch_market"].pool == "public_api" and not by_id["fetch_ops"].soft


def test_no_dag_sets_its_own_failure_callback():
    for path in DAGS.rglob("*.py"):
        assert "on_failure_callback" not in path.read_text(encoding="utf-8"), path


def test_a_step_behind_a_flag_is_left_out_until_the_flag_is_on(monkeypatch):
    def left_out(shadow):
        return {step.task_id for step in CHAINS["platform_daily"]} - {step.task_id for step in steps_for("platform_daily", "prod", shadow)}

    assert left_out(None) == {"fetch_market", "parity"}
    assert left_out("on") == {"fetch_market"}
    monkeypatch.setitem(FLAGS, "MARKET_FEEDS", True)
    assert left_out("on") == set()


def test_the_test_stack_neither_syncs_nor_pings():
    prod, test = ([step.task_id for step in steps_for("platform_daily", environment, None)] for environment in ("prod", "test"))
    assert [task_id for task_id in prod if task_id not in test] == ["sync_kitchen", "ping"]


def test_a_failed_feed_does_not_stop_the_sync_and_a_failed_sheet_does(monkeypatch):
    monkeypatch.setitem(FLAGS, "MARKET_FEEDS", True)
    waits = dependencies(steps_for("platform_daily", "prod", "on"))
    assert waits["fetch_market"] == (["fetch_ops"], "all_success")
    assert waits["sync_kitchen"] == (["fetch_ops", "fetch_market"], "all_done_min_one_success")
    assert waits["load_raw"] == (["sync_kitchen"], "all_success")


def test_without_the_feeds_the_daily_chain_is_a_straight_line():
    waits = dependencies(steps_for("platform_daily", "prod", None))
    task_ids = list(waits)
    assert waits == {task_id: (task_ids[max(position - 1, 0):position], "all_success") for position, task_id in enumerate(task_ids)}


def test_a_soft_step_that_opens_a_chain_cannot_stop_it():
    waits = dependencies([Step("feed", "", soft=True), Step("load", ""), Step("build", "")])
    assert waits == {"feed": ([], "all_success"), "load": (["feed"], "all_done"), "build": (["load"], "all_success")}


def test_the_daily_dag_gives_up_after_six_hours():
    assert "dagrun_timeout=timedelta(hours=6)" in (DAGS / "platform_daily.py").read_text(encoding="utf-8")
