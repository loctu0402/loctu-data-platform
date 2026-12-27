import json
import os
from datetime import timedelta

import pendulum
import requests
from airflow import DAG
from airflow.timetables.trigger import CronTriggerTimetable

try:
    from airflow.providers.standard.operators.bash import BashOperator
except ImportError:
    from airflow.operators.bash import BashOperator

from platform_dates import as_of_for

REPO = os.environ.get("PLATFORM_REPO", "/opt/airflow/repo/current")
AS_OF = "{{ as_of(logical_date | default(none)) }}"
DBT = f"cd {REPO}/dbt && dbt"
DBT_ARGS = "--target prod --profiles-dir . --vars '{as_of: " + AS_OF + "}'"


def alert_chat(context):
    webhook = os.environ.get("CHAT_WEBHOOK_URL")
    if not webhook:
        return
    ti = context["task_instance"]
    logical_date = context.get("logical_date")
    day = as_of_for(logical_date) if logical_date else "as-of unknown because the run has no logical date"
    text = f"*{ti.dag_id}.{ti.task_id}* failed for {day} (try {ti.try_number}). Log: {ti.log_url}"
    requests.post(webhook, data=json.dumps({"text": text}), headers={"Content-Type": "application/json"}, timeout=10)


default_args = {
    "owner": "analytics-engineering",
    "retries": 2,
    "retry_delay": timedelta(minutes=15),
    "on_failure_callback": alert_chat,
}

with DAG(
    dag_id="platform_daily",
    start_date=pendulum.datetime(2026, 11, 30, 0, 30, tz="Asia/Ho_Chi_Minh"),
    schedule=CronTriggerTimetable("30 0 * * *", timezone="Asia/Ho_Chi_Minh"),
    catchup=False,
    max_active_runs=1,
    default_args=default_args,
    user_defined_macros={"as_of": as_of_for},
    tags=["gold", "report", "agent"],
) as dag:
    load = BashOperator(task_id="legacy_load", bash_command=f"cd {REPO} && python ingestion/legacy_load.py --as-of {AS_OF}")
    freshness = BashOperator(task_id="source_freshness", bash_command=f"{DBT} source freshness {DBT_ARGS}")
    silver = BashOperator(task_id="build_silver", bash_command=f"{DBT} build --select silver utilities {DBT_ARGS}")
    gold = BashOperator(task_id="build_gold", bash_command=f"{DBT} build --select gold {DBT_ARGS}")
    golden = BashOperator(task_id="golden_eval", bash_command=f"cd {REPO} && python tools/eval_golden.py --live --target prod --as-of {AS_OF}")
    report = BashOperator(
        task_id="daily_report",
        bash_command=f"cd {REPO} && python report/daily_report.py --as-of {AS_OF} --send",
        retries=6,
        retry_delay=timedelta(minutes=20),
    )

    load >> freshness >> silver >> gold >> [golden, report]
