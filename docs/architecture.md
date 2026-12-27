# Architecture

The platform is moving from Google Cloud and BigQuery to an Azure VM and Snowflake. The move replaces the adapters and keeps what the core says: the models, the metric definitions and the golden answers. Their SQL is rewritten for Snowflake.

A name marked † is added by this migration and is not in the repo yet.

## Core

| Part of the core | Where it is |
|---|---|
| Model names, grains, columns and their meaning | `dbt/models/silver` and `dbt/models/gold` |
| Enforced contracts on gold, the dbt tests and unit tests | `dbt/` |
| Metric definitions and gotchas | `kb/`, the knowledge base |
| Golden cases: the question, the SQL that answers it from gold and the SQL that recomputes it from silver. The two must agree for the as-of date of the run, and no number is pinned. | `evals/golden` |
| The story the data is generated from | `ingestion/story.yml` |

The as-of date is the business day a run is for.

## Ports

A port is a contract the core states once, and an adapter is one tool that fulfils it. Driving adapters call into the core. Driven adapters are what the core needs underneath.

| Port | Side | Contract, where it is written | Legacy adapter | Target adapter | Production adapter |
|---|---|---|---|---|---|
| Run | driving | The chain land, freshness, build, eval, report. Every step takes `--as-of` and never reads the clock for a business day. A rerun for the same date leaves gold unchanged. | Airflow on a VM, DAG `platform_daily`, released from a self-hosted runner | Airflow 3 in Docker Compose on an Azure VM, image built in CI | the same image on Kubernetes |
| Verification | driving | dbt tests, unit tests, `evals/golden/*.yaml` run by `tools/eval_golden.py --live --as-of`, and `tools/parity.py` † while both warehouses run | the live eval on BigQuery | the same command on Snowflake, and `dbt_ci` † in CI | the same |
| Serving | driving | Gold models with enforced contracts, listed in `dbt/models/gold/_exposures.yml`. A consumer reads gold or the semantic view and nothing below. | daily report by email and chat | Sigma, the daily report, the semantic view behind MCP | the same, Omni as an option |
| Source | driven | `dbt/models/bronze/_bronze__sources.yml`: tables, columns, a loaded-at column, freshness thresholds. Only staging models call `source()`. | `ingestion/legacy_load.py`, full reload with `WRITE_TRUNCATE` | Fivetran for the database, `fetch_*.py` and `load_raw.py` † for the rest, append-only | the same, more connectors |
| Warehouse | driven | SQL: macros in `dbt/macros` and dbt's cross-database macros. Python: `connect`, `scalar`, `frame`, `append` in one module per engine. | `dbt-bigquery`, `tools/bq.py` † | `dbt-snowflake`, `tools/sf.py` † | the same |
| Environment | driven | Targets in `dbt/profiles.yml`, layer schemas from `generate_schema_name`, credentials from environment variables | one Google Cloud project, datasets, a key file | one Snowflake account, six databases, roles, key pairs, a resource monitor in `snowflake/setup/*.sql` † | the same objects managed by Terraform |
| Access | driven | Who may see which rows and columns, written as expectations in `tools/check_access.py` † | a dataset per layer, one service account key | roles, a masking policy, a row access policy, grants on the semantic view | the same, plus SSO groups per department |

## Port rules

`tools/ports.py` reports a file that breaks one of these rules, with the fix. CI does not run it yet, because the models still hold BigQuery SQL.

| Rule | What it says | What the tool reports |
|---|---|---|
| R1 | SQL that only one warehouse accepts lives in `dbt/macros`, not in a model or a test. | Under `dbt/models` or `dbt/tests`, a listed function name outside `config()`, or a cast to a listed type such as `as float64)`, also inside `config()`. |
| R2 | Only a staging model reads a source. | A model not named `stg_*` that calls `source()`. |
| R3 | An exposure depends only on gold models. | A dependency in `dbt/models/gold/_exposures.yml` that is not a gold model. |
| R4 | Only the adapter modules, `tools/sf.py` † and `tools/bq.py` †, import a warehouse client. | Any other Python file that imports the Snowflake or BigQuery client. |
| R5 | A model or a test never reads the clock. The date comes from `as_of()`. | A clock function under `dbt/models` or `dbt/tests`. |

## Migration inventory

Each row names a part of the legacy stack, its port and its replacement. Under Evidence, `repo` means the file is in the repo at the tag `legacy-bigquery`, and `requirement` means the platform has to do it and the legacy code does not. The tag is cut once the legacy reads the real sources for an as-of date, and it never moves.

| # | Port | Legacy on Google Cloud | Evidence | Target | Production choice |
|---|---|---|---|---|---|
| 1 | Source | kitchen tables in Postgres, read whole each night | repo | Fivetran Free into `RAW`, by change | Fivetran for tables read by day, a change stream from the database log for tables read within minutes |
| 2 | Source | wallet parquet and app event JSON under a file root, a bucket in production, read whole each night | repo | `load_raw.py` †, two day partitions per run, append-only | Snowpipe or the same loader |
| 3 | Source | the ops sheet exists and the legacy does not load it | requirement for the sheet; repo: no model reads it | `fetch_sheets.py` then `load_raw.py` † into `RAW.OPS` | the same |
| 4 | Source | no outside data | requirement | `fetch_market.py` then `load_raw.py` † into `RAW.MARKET`, added after cutover | the same, with paid feeds where the free ones are thin |
| 5 | Environment | one project; datasets `bronze_wallet`, `bronze_app`, `bronze_kitchen`, `silver` and `gold` in production, `dbt_dev_*` in development | repo | databases `RAW`, `ANALYTICS`, `ANALYTICS_STAGING`, `ANALYTICS_DEV`, `ANALYTICS_CI`, `ANALYTICS_TEST` | the same, by Terraform |
| 6 | Environment | service account key file, secret `GCP_SA_KEY` | repo | key pair per service user, one role per job | SSO for people, a key vault for services |
| 7 | Environment | cost guard `maximum_bytes_billed` | repo | X-Small warehouses with `auto_suspend = 60` and `auto_resume`, a statement timeout, a resource monitor | a warehouse and a monitor per team |
| 8 | Warehouse | `dbt-bigquery`, BigQuery functions in models and tests | repo | `dbt-snowflake`; ANSI SQL, cross-database macros, project macros | the same |
| 9 | Warehouse | SQL of the golden cases and the knowledge base in BigQuery dialect | repo | the same SQL in Snowflake dialect, golden cases with `date '{as_of}'` | the same |
| 10 | Warehouse | `google.cloud.bigquery` imported in 3 files | repo | `tools/sf.py` †, with `tools/bq.py` † only until cutover | the same |
| 11 | Warehouse | `fct_orders` merged with a three-day lookback, other gold as tables, silver mostly as views | repo | the same settings; the lookback becomes a var with a test that names late deliveries | the same, merge frequency tuned for cost |
| 12 | Access | a dataset per layer, one service account key | requirement | roles per persona, masking on `customer_phone`, row access per kitchen | the same policies, groups from SSO |
| 13 | Run | DAG `platform_daily`, schedule `30 0 * * *`, 2 retries, one full reload a day | repo | `platform_daily` with `--as-of`, plus `orders_intraday` † three times a day | the same |
| 14 | Run | Airflow on a VM, released by `deploy/sync_release.sh` from a self-hosted runner that `deploy/install_runner.sh` registers | repo; no script there installs Airflow | Docker Compose, image built in CI, deployed by OIDC and Run Command, a test stack | Kubernetes, Helm, one pod per task |
| 15 | Run | no cleanup task and no backup of the Airflow database | repo: none exists at the tag | DAG `maintenance` †: `airflow db clean`, log cleanup, nightly `pg_dump`, disk check | the same, retention from policy |
| 16 | Run | chat alert on task failure, a callback set inside the DAG file | repo | a listener plugin for every DAG: one message per failed task after its retries, one for a run that failed without one, one on recovery; Healthchecks.io on a missed run | the same plugin posting to an on-call tool |
| 17 | Verification | `ci.yml` rounds, live eval with `GCP_SA_KEY` | repo | the same rounds; `dbt_ci` † with `state:modified+`, defer and clone; DAG import check | the same, CI on its own account |
| 18 | Serving | Cube models, Looker Studio exposure | repo | removed; Sigma on gold | Omni or Sigma |
| 19 | Serving | `report/daily_report.py`, email and chat | repo | the same report reading Snowflake, HTML with inline CSS, Slack card | the same |
| 20 | Serving | exposure `analytics_agent`, no access control | repo | semantic view behind the Snowflake-managed MCP server, per-person sign-in | the same, private network only |

The history of the three kitchen tables is carried once from the legacy bronze datasets into `RAW.KITCHEN_HISTORY`. It is data and not a component, so no row holds it. The legacy drops `customer_phone` when it loads bronze, so the column is null in the history rows, a known difference.

In `kb/` and `evals/golden` the SQL is ported, while the definitions and the answers stay. These stay as they are: `tools/gate.py`, `tools/ground.py`, `tools/kb.py`, `tools/detect.py`, `tools/ci_report.py`, the generator and its story.

## Sources read

- 2026-12-27, https://open-meteo.com/en/docs/historical-weather-api: the archive endpoint, its latitude, longitude, start_date, end_date, daily and timezone parameters, and the daily variables temperature_2m_max, temperature_2m_min and rain_sum.
- 2026-12-27, https://open-meteo.com/en/licence: the API data is offered under CC BY 4.0, which asks for credit.
- 2026-12-27, https://open-meteo.com/en/terms: the free API is for non-commercial use, under 10,000 calls a day.
- 2026-12-27, https://frankfurter.dev/: the public API at api.frankfurter.dev needs no key, and v2 is the current version.
- 2026-12-27, https://api.frankfurter.dev/v2/openapi.json: the /v2/rate/{base}/{quote} route, its date parameter and the date and rate fields of the answer.
- 2026-12-27, https://holidays.readthedocs.io/en/latest/: the years and language arguments, and en_US as one of the languages for Viet Nam.
- 2026-12-27, https://airflow.apache.org/docs/apache-airflow/stable/authoring-and-scheduling/timetable.html: version 3.4.1, a bare cron string resolves to CronTriggerTimetable because [scheduler] create_cron_data_intervals defaults to False, the logical date is then the time the run fires, and the import path is airflow.timetables.trigger.CronTriggerTimetable.
- 2026-12-27, https://airflow.apache.org/docs/apache-airflow/stable/authoring-and-scheduling/timezone.html: version 3.4.1, a time-zone-aware start date is supplied with pendulum, and standard library time zones are disallowed in DAGs.
- 2026-12-27, https://airflow.apache.org/docs/apache-airflow/stable/core-concepts/dag-run.html: version 3.4.1, the logical date of a run is its data_interval_start for both kinds of timetable, which for the default zero-width trigger timetable equals the trigger time; airflow dags trigger --logical-date defaults to the current date in UTC; the page does not say whether a manual run can have none.
- 2026-12-27, https://airflow.apache.org/docs/apache-airflow/stable/templates-ref.html: version 3.4.1, ds, ts and the variables derived from them are only available when the run has a logical date, and asset-triggered Dags have no logical date and provide no logical_date variable.
- 2026-12-27, https://docs.snowflake.com/en/sql-reference/sql/alter-account: ALTER ACCOUNT SET RESOURCE_MONITOR names the monitor for all warehouses, and ACCOUNTADMIN runs it.
- 2026-12-27, https://docs.snowflake.com/en/user-guide/resource-monitors: an account monitor and a warehouse monitor can both exist, whichever reaches its suspend threshold first suspends the warehouse, and a warehouse has at most one monitor below the account level.
- 2026-12-27, https://docs.snowflake.com/en/sql-reference/sql/alter-resource-monitor: ALTER RESOURCE MONITOR SET CREDIT_QUOTA changes the quota without affecting the credits used to date.
- 2026-12-27, https://docs.snowflake.com/en/sql-reference/sql/grant-ownership: COPY CURRENT GRANTS keeps the outbound grants and MANAGE GRANTS allows it; the statement fails if existing grants are neither copied nor revoked.
- 2026-12-27, https://docs.snowflake.com/en/sql-reference/sql/grant-privilege: CREATE DATABASE is granted ON ACCOUNT, and future grants in a database need MANAGE GRANTS.
- 2026-12-27, https://docs.snowflake.com/en/developer-guide/python-connector/python-connector-api: with quote_identifiers False, write_pandas does not double-quote identifiers.
- 2026-12-27, https://docs.snowflake.com/en/sql-reference/sql/create-warehouse: size, auto suspend, auto resume, initially suspended and the statement timeout.
- 2026-12-27, https://docs.snowflake.com/en/user-guide/cost-understanding-compute: per-second billing with a 60-second minimum at each start.
- 2026-12-27, https://docs.snowflake.com/en/sql-reference/sql/create-resource-monitor: quota, frequency with a start time, triggers, account administrators only.
- 2026-12-27, https://docs.snowflake.com/en/sql-reference/sql/alter-warehouse: only ACCOUNTADMIN assigns a warehouse to a monitor.
- 2026-12-27, https://docs.snowflake.com/en/sql-reference/sql/create-user: TYPE = SERVICE, RSA_PUBLIC_KEY, default role, warehouse and secondary roles.
- 2026-12-27, https://docs.snowflake.com/en/sql-reference/sql/use-secondary-roles: NONE turns secondary roles off.
- 2026-12-27, https://docs.snowflake.com/en/developer-guide/python-connector/python-connector-connect: key-pair sign-in with private_key_file.
