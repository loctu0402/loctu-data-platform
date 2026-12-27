import importlib.util
import json
import sys
from datetime import datetime
from pathlib import Path
from types import ModuleType, SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
import requests
from jinja2 import Environment, StrictUndefined, Template
from platform_dates import as_of_for

DAG_FILE = Path(__file__).resolve().parents[1] / "airflow" / "dags" / "platform_daily.py"
RUN = datetime(2026, 12, 2, 0, 30, tzinfo=ZoneInfo("Asia/Ho_Chi_Minh"))
REPO = "/opt/airflow/repo/current"
COMMANDS = {
    "legacy_load": f"cd {REPO} && python ingestion/legacy_load.py --as-of 2026-12-01",
    "source_freshness": f"cd {REPO}/dbt && dbt source freshness --target prod --profiles-dir . --vars '{{as_of: 2026-12-01}}'",
    "build_silver": f"cd {REPO}/dbt && dbt build --select silver utilities --target prod --profiles-dir . --vars '{{as_of: 2026-12-01}}'",
    "build_gold": f"cd {REPO}/dbt && dbt build --select gold --target prod --profiles-dir . --vars '{{as_of: 2026-12-01}}'",
    "golden_eval": f"cd {REPO} && python tools/eval_golden.py --live --target prod --as-of 2026-12-01",
    "daily_report": f"cd {REPO} && python report/daily_report.py --as-of 2026-12-01 --send",
}


@pytest.fixture
def loaded(monkeypatch):
    seen = SimpleNamespace(tasks={}, edges=[])

    class DAG:
        def __init__(self, **kwargs):
            seen.dag = kwargs

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    class BashOperator:
        def __init__(self, task_id, bash_command, **kwargs):
            self.task_id, self.bash_command, self.kwargs = task_id, bash_command, kwargs
            seen.tasks[task_id] = self

        def __rshift__(self, other):
            seen.edges += [(self.task_id, t.task_id) for t in (other if isinstance(other, list) else [other])]
            return other

    def stand_in(name, **attrs):
        module = ModuleType(name)
        vars(module).update(attrs)
        monkeypatch.setitem(sys.modules, name, module)

    stand_in("airflow", DAG=DAG)
    stand_in("airflow.providers")
    stand_in("airflow.providers.standard")
    stand_in("airflow.providers.standard.operators")
    stand_in("airflow.providers.standard.operators.bash", BashOperator=BashOperator)
    stand_in("airflow.timetables")
    stand_in("airflow.timetables.trigger", CronTriggerTimetable=lambda *args, **kwargs: ("cron trigger", args, kwargs))
    stand_in("pendulum", datetime=lambda *args, **kwargs: ("pendulum", args, kwargs))
    monkeypatch.delenv("PLATFORM_REPO", raising=False)
    spec = importlib.util.spec_from_file_location("platform_daily", DAG_FILE)
    seen.module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(seen.module)
    return seen


def test_the_load_runs_first_and_the_report_after_gold(loaded):
    assert loaded.edges == [
        ("legacy_load", "source_freshness"),
        ("source_freshness", "build_silver"),
        ("build_silver", "build_gold"),
        ("build_gold", "golden_eval"),
        ("build_gold", "daily_report"),
    ]


def test_every_command_names_the_as_of_of_the_run(loaded):
    rendered = {name: Template(task.bash_command).render(as_of=as_of_for, logical_date=RUN) for name, task in loaded.tasks.items()}
    assert rendered == COMMANDS


def test_a_run_without_a_logical_date_stops_with_the_reason(loaded):
    env = Environment(undefined=StrictUndefined)
    for task in loaded.tasks.values():
        for context in ({}, {"logical_date": None}):
            with pytest.raises(ValueError, match="no logical date"):
                env.from_string(task.bash_command).render(as_of=as_of_for, **context)


def test_no_command_writes_to_a_source_or_reads_the_clock(loaded):
    commands = " ".join(task.bash_command for task in loaded.tasks.values())
    assert not [word for word in ("generate.py", "{{ ds }}", "current_date") if word in commands]


def test_the_run_fires_at_half_past_midnight_in_vietnam(loaded):
    assert loaded.dag["schedule"] == ("cron trigger", ("30 0 * * *",), {"timezone": "Asia/Ho_Chi_Minh"})
    assert loaded.dag["start_date"] == ("pendulum", (2026, 11, 30, 0, 30), {"tz": "Asia/Ho_Chi_Minh"})
    assert loaded.dag["catchup"] is False and loaded.dag["max_active_runs"] == 1
    assert loaded.dag["user_defined_macros"]["as_of"] is as_of_for


def alert(loaded, monkeypatch, **context):
    posted = []
    monkeypatch.setenv("CHAT_WEBHOOK_URL", "https://chat.invalid/hook")
    monkeypatch.setattr(requests, "post", lambda url, **kwargs: posted.append(json.loads(kwargs["data"])["text"]))
    ti = SimpleNamespace(dag_id="platform_daily", task_id="build_gold", try_number=3, log_url="https://airflow.invalid/log")
    loaded.module.alert_chat({"task_instance": ti, **context})
    return posted


def test_a_failure_alert_names_the_as_of(loaded, monkeypatch):
    assert loaded.dag["default_args"]["on_failure_callback"] is loaded.module.alert_chat
    assert "failed for 2026-12-01 (try 3)" in alert(loaded, monkeypatch, logical_date=RUN)[0]


@pytest.mark.parametrize("context", [{}, {"logical_date": None}])
def test_a_failure_alert_is_still_posted_without_a_logical_date(loaded, monkeypatch, context):
    [text] = alert(loaded, monkeypatch, **context)
    assert "platform_daily.build_gold" in text and "as-of unknown" in text
