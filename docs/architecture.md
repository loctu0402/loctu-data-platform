# Architecture

## Sources read

- 2026-12-27, https://open-meteo.com/en/docs/historical-weather-api: the archive endpoint, its latitude, longitude, start_date, end_date, daily and timezone parameters, and the daily variables temperature_2m_max, temperature_2m_min and rain_sum.
- 2026-12-27, https://open-meteo.com/en/licence: the API data is offered under CC BY 4.0, which asks for credit.
- 2026-12-27, https://open-meteo.com/en/terms: the free API is for non-commercial use, under 10,000 calls a day.
- 2026-12-27, https://frankfurter.dev/: the public API at api.frankfurter.dev needs no key, and v2 is the current version.
- 2026-12-27, https://api.frankfurter.dev/v2/openapi.json: the /v2/rate/{base}/{quote} route, its date parameter and the date and rate fields of the answer.
- 2026-12-27, https://holidays.readthedocs.io/en/latest/: the years and language arguments, and en_US as one of the languages for Viet Nam.
- 2026-12-27, https://airflow.apache.org/docs/apache-airflow/stable/authoring-and-scheduling/timetable.html: version 3.4.1, a bare cron string resolves to CronTriggerTimetable because [scheduler] create_cron_data_intervals defaults to False, the logical date is then the time the run fires, and the import path is airflow.timetables.trigger.CronTriggerTimetable.
- 2026-12-27, https://airflow.apache.org/docs/apache-airflow/stable/authoring-and-scheduling/timezone.html: version 3.4.1, a time-zone-aware start date is supplied with pendulum, and standard library time zones are disallowed in DAGs.
- 2026-12-27, https://airflow.apache.org/docs/apache-airflow/stable/core-concepts/dag-run.html: version 3.4.1, the logical date is the start of the data interval, and the page does not say whether a manual run can have none.
