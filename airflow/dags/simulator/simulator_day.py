from datetime import timedelta

import pendulum
from airflow.timetables.trigger import CronTriggerTimetable

from platform_common import build
from platform_dates import as_of_for

dag = build(
    "simulator_day",
    schedule=CronTriggerTimetable("10 0 * * *", timezone="Asia/Ho_Chi_Minh"),
    start_date=pendulum.datetime(2026, 11, 30, 0, 10, tz="Asia/Ho_Chi_Minh"),
    catchup=False,
    max_active_runs=1,
    dagrun_timeout=timedelta(hours=2),
    user_defined_macros={"as_of": as_of_for},
    tags=["simulator"],
)
