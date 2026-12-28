import pendulum
from airflow.timetables.trigger import CronTriggerTimetable

from platform_common import build

dag = build(
    "maintenance",
    schedule=CronTriggerTimetable("0 3 * * *", timezone="Asia/Ho_Chi_Minh"),
    start_date=pendulum.datetime(2026, 11, 30, 3, 0, tz="Asia/Ho_Chi_Minh"),
    catchup=False,
    max_active_runs=1,
)
