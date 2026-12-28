from pathlib import Path

from platform_tasks import CHAINS, FLAGS, NO_AS_OF, steps_for, trigger_rules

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


def test_only_the_step_after_a_soft_one_starts_whatever_its_upstream_did():
    steps = CHAINS["platform_daily"]
    rules = {step.task_id: rule for step, rule in zip(steps, trigger_rules(steps), strict=True)}
    assert {task_id: rule for task_id, rule in rules.items() if rule != "all_success"} == {"sync_kitchen": "all_done"}
