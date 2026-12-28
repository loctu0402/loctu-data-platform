from datetime import timedelta

import pendulum
from airflow.timetables.trigger import CronTriggerTimetable

from platform_common import build

dag = build(
    "refresh_test_clone",
    schedule=CronTriggerTimetable("0 2 * * *", timezone="Asia/Ho_Chi_Minh"),
    start_date=pendulum.datetime(2026, 11, 30, 2, 0, tz="Asia/Ho_Chi_Minh"),
    catchup=False,
    max_active_runs=1,
    dagrun_timeout=timedelta(hours=2),
)
