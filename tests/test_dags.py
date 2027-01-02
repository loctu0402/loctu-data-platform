import re

import pytest
from conftest import ROOT
from platform_tasks import CHAINS, FLAGS, NO_AS_OF, Step, dependencies, enabled, steps_for
from test_ci_tools import run_bash

DAGS = ROOT / "airflow" / "dags"


def test_the_daily_chain_is_in_the_designed_order():
    assert [step.task_id for step in CHAINS["platform_daily"]] == [
        "fetch_ops", "fetch_market", "sync_kitchen", "load_raw", "schema_notice", "source_freshness",
        "dbt_build", "golden_eval", "daily_report", "parity", "ping"]


def test_every_platform_step_takes_the_as_of():
    for dag, steps in CHAINS.items():
        for step in steps:
            assert ("as_of(logical_date | default(none)) }}" in step.command) == (step.task_id not in NO_AS_OF), f"{dag}.{step.task_id}"


def test_only_the_simulators_write_to_a_source():
    for dag, steps in CHAINS.items():
        for step in steps:
            assert ("generate.py" in step.command) == (dag.startswith("simulator") and step.task_id == "generate"), f"{dag}.{step.task_id}"


def test_only_the_simulators_hold_the_address_of_the_source_database():
    for dag, steps in CHAINS.items():
        for step in steps:
            assert ("platform_pg_dsn" in step.command.lower()) == dag.startswith("simulator"), f"{dag}.{step.task_id}"
    for name in (".env.example", "docker-compose.yml"):
        assert "platform_pg_dsn" not in (ROOT / "ops" / "compose" / name).read_text(encoding="utf-8").lower(), name


def test_the_day_simulator_checks_the_structure_first_and_writes_whatever_the_check_says():
    waits = dependencies(steps_for("simulator_day", "prod", None))
    assert waits == {"source_schema": ([], "all_success"), "generate": (["source_schema"], "all_done")}
    assert [step.task_id for step in CHAINS["simulator_intraday"]] == ["generate"]


def test_every_chain_is_known():
    assert set(CHAINS) == {"platform_daily", "orders_intraday", "maintenance", "refresh_test_clone", "simulator_day", "simulator_intraday"}


def test_the_test_stack_holds_no_simulator_clone_or_cleanup():
    assert [dag for dag in sorted(CHAINS) if enabled(dag, "test")] == ["orders_intraday", "platform_daily"]
    assert [dag for dag in sorted(CHAINS) if enabled(dag, None)] == ["orders_intraday", "platform_daily"]
    assert all(enabled(dag, "prod") for dag in CHAINS)


def test_intraday_builds_orders_and_no_aggregate():
    build = [step for step in CHAINS["orders_intraday"] if step.task_id == "build_orders"][0]
    assert "fct_orders" in build.command and "agg_" not in build.command and "gold " not in build.command
    assert "--indirect-selection buildable" in build.command


@pytest.mark.parametrize("mode, code", [("dry-run", 1), ("send", 0)])
def test_after_the_cutover_a_report_that_is_not_sent_fails_the_intraday_run(tmp_path, mode, code):
    last = steps_for("orders_intraday", "prod", None)[-1]
    result = run_bash(last.command, tmp_path, REPORT_MODE=mode)
    assert (last.task_id, last.retries, result.returncode) == ("report_mode", 0, code)
    assert ("reaches nobody" in result.stdout) == (code == 1)


def test_the_test_stack_may_leave_the_report_in_dry_run():
    assert [step.task_id for step in steps_for("orders_intraday", "test", None)] == ["freshness_kitchen", "build_orders"]


def test_the_intraday_runs_start_after_the_report_is_switched_and_stop_before_it():
    runbook = (ROOT / "migration" / "cutover.md").read_text(encoding="utf-8")
    switch, rollback = (runbook.partition(f"\n## {title}\n")[2].partition("\n## ")[0] for title in ("Switch", "Rollback"))
    assert 0 < switch.index("`REPORT_MODE` to `send`") < switch.index("Unpause `orders_intraday`")
    assert 0 < rollback.index("Pause the intraday DAGs") < rollback.index("`REPORT_MODE` to `dry-run`")


def test_a_failed_cleanup_stops_no_other_step_of_the_maintenance():
    waits = dependencies(steps_for("maintenance", "prod", None))
    assert list(waits) == ["db_clean", "log_clean", "landing_clean", "metadata_dump", "disk_check"]
    assert {rule for upstream, rule in waits.values() if upstream} == {"all_done"}


def test_a_cleanup_deletes_old_files_under_one_named_folder():
    commands = {step.task_id: step.command for step in CHAINS["maintenance"]}
    assert commands["log_clean"] == "find /opt/airflow/logs -type f -mtime +5 -delete"
    assert commands["landing_clean"] == "find /opt/landing -type f -name 'as_of=*.json*' -mtime +30 -delete"


def test_the_dump_is_named_after_the_as_of_of_its_run():
    commands = {step.task_id: step.command for step in CHAINS["maintenance"]}
    assert commands["metadata_dump"].endswith("dump_metadata.sh {{ as_of(logical_date | default(none)) }}")
    assert 'user_defined_macros={"as_of": as_of_for}' in (DAGS / "maintenance.py").read_text(encoding="utf-8")


def test_every_file_a_step_runs_is_in_the_image():
    copied = re.findall(r"^COPY --chown=airflow:root (\S+) /opt/platform/", (ROOT / "airflow" / "Dockerfile").read_text(encoding="utf-8"), re.M)
    for dag, steps in CHAINS.items():
        for step in steps:
            for path in re.findall(r"[\w/]+\.(?:py|sh)\b", step.command):
                assert (ROOT / path).is_file() and any(path.startswith(f"{folder}/") for folder in copied), f"{dag}.{step.task_id} {path}"


def test_the_alert_page_names_every_step():
    page = (ROOT / "docs" / "alerts.md").read_text(encoding="utf-8")
    missing = {step.task_id for steps in CHAINS.values() for step in steps if f"`{step.task_id}`" not in page}
    assert missing == set()


def test_every_named_detector_exists():
    section = (ROOT / "docs" / "alerts.md").read_text(encoding="utf-8").partition("\n## Failures that send no message\n")[2].partition("\n## ")[0]
    named = [re.findall(r"`([^`]+)`", row.split("|")[2]) for row in re.findall(r"^\| .+", section, re.M)[1:]]
    assert named and all(named)
    steps = {step.task_id for chain in CHAINS.values() for step in chain}
    tests = {path.stem for path in (ROOT / "dbt" / "tests").glob("*.sql")} | {path.stem.removeprefix("test_") for path in (ROOT / "dbt" / "macros").glob("test_*.sql")}
    tools = {f"tools/{path.name}" for path in (ROOT / "tools").glob("*.py")}
    assert {detector for row in named for detector in row} - steps - tests - tools == set()


def test_the_runbook_ends_the_switch_before_the_first_intraday_load():
    [hour] = re.findall(r'CronTriggerTimetable\("0 (\d+),', (DAGS / "orders_intraday.py").read_text(encoding="utf-8"))
    runbook = (ROOT / "migration" / "cutover.md").read_text(encoding="utf-8")
    assert f"before {hour}:00, when the first intraday load, `orders_intraday`, starts" in runbook


def test_a_failed_parity_stops_the_ping_until_the_task_is_a_success():
    waits = dependencies(steps_for("platform_daily", "prod", "on"))
    assert waits["ping"] == (["parity"], "all_success")
    page = (ROOT / "docs" / "alerts.md").read_text(encoding="utf-8")
    assert "mark the task `parity` of that run as success in the Airflow UI" in page


def test_no_command_ends_like_a_template_file():
    for dag, steps in CHAINS.items():
        for step in steps:
            assert not step.command.endswith((".sh", ".bash")), f"{dag}.{step.task_id}"


def test_an_outside_feed_cannot_stop_the_run_and_the_sheet_can():
    by_id = {step.task_id: step for step in CHAINS["platform_daily"]}
    assert by_id["fetch_market"].soft and by_id["fetch_market"].pool == "public_api" and not by_id["fetch_ops"].soft


def test_no_dag_sets_its_own_failure_callback():
    for path in DAGS.rglob("*.py"):
        assert "on_failure_callback" not in path.read_text(encoding="utf-8"), path


def test_no_dag_sets_whether_it_starts_paused():
    for path in DAGS.rglob("*.py"):
        assert "is_paused_upon_creation" not in path.read_text(encoding="utf-8"), path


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


def test_the_ping_gives_up_after_a_minute():
    ping = [step for step in CHAINS["platform_daily"] if step.task_id == "ping"][0]
    assert ping.command == 'curl -fsS --max-time 60 "$HEALTHCHECK_URL"'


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


def test_every_other_dag_gives_up_after_two_hours():
    for dag in set(CHAINS) - {"platform_daily"}:
        [path] = DAGS.rglob(f"{dag}.py")
        assert "dagrun_timeout=timedelta(hours=2)" in path.read_text(encoding="utf-8"), dag
