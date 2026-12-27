# Migration inventory

Each row names a part of the legacy stack, its port and its replacement. Under Evidence, `repo` means [the legacy repo](https://github.com/loctu0402/airflow-bigquery-legacy) holds the file. `requirement` means the platform has to do it and the legacy has no code for it. The ports are described in [docs/architecture.md](../docs/architecture.md).

## Components

| # | Port | Legacy on Google Cloud | Evidence | Target |
|---|---|---|---|---|
| 1 | Source | kitchen tables in Postgres, read whole each night | repo | Fivetran Free into `RAW`, by change |
| 2 | Source | wallet parquet and app event JSON in a bucket, read whole each night | repo | `load_raw.py`, every day since the last load and at least from yesterday, append-only |
| 3 | Source | the ops sheet exists and the legacy does not load it | requirement for the sheet; repo: no script reads it | `fetch_sheets.py` then `load_raw.py` into `RAW.OPS` |
| 4 | Source | no outside data | requirement | `fetch_market.py` then `load_raw.py` into `RAW.MARKET`, added after cutover |
| 5 | Environment | one project with the datasets `bronze_wallet`, `bronze_app`, `bronze_kitchen`, `silver` and `gold`; the DDL scripts create the tables of `silver` and `gold`, and the loader creates bronze; no development copy | repo | databases `RAW`, `ANALYTICS`, `ANALYTICS_STAGING`, `ANALYTICS_DEV`, `ANALYTICS_CI`, `ANALYTICS_TEST` |
| 6 | Environment | service account key file | repo names the variable, not the key | key pair per service user, one role per job |
| 7 | Environment | `run_sql.py` sets `maximum_bytes_billed` on every query | repo | X-Small warehouses with `auto_suspend = 60` and `auto_resume`, a statement timeout, resource monitors |
| 8 | Warehouse | BigQuery SQL written by hand in DDL and DML scripts | repo | `dbt-snowflake`; ANSI SQL, cross-database macros, project macros |
| 9 | Warehouse | no golden cases | repo: none exists | golden SQL in Snowflake dialect with `date '{as_of}'` |
| 10 | Warehouse | the BigQuery client imported in the loader, the SQL runner and the report | repo | `tools/sf.py`; `tools/bq.py` only until the legacy is switched off |
| 11 | Warehouse | `fct_orders` deleted and inserted for three days back, the other tables by day, `dim_account` merged by key | repo | first the same write pattern; then `fct_orders` merged on `order_id`, with the lookback as a var and a test that names late deliveries |
| 12 | Access | a dataset per team, IAM per dataset | requirement | roles per persona, masking on `customer_phone`, row access per kitchen |
| 13 | Run | DAG `platform_daily`, schedule `30 0 * * *`, 2 retries, one full reload a day, then the SQL scripts | repo | `platform_daily` with dbt, plus `orders_intraday` three times a day |
| 14 | Run | Airflow on a VM, installed by hand with pip, released by `deploy/sync_release.sh` | repo for the script | Docker Compose, image built in CI, deployed by OIDC and Run Command, a test stack |
| 15 | Run | no cleanup task and no backup of the Airflow database | repo: none exists | a `maintenance` DAG: `airflow db clean`, log cleanup, nightly `pg_dump`, disk check |
| 16 | Run | chat alert on task failure, a callback set inside the DAG file | repo | a listener plugin for every DAG: one message per failed task after its retries, one for a run that failed without one, one on recovery; Healthchecks.io on a missed run |
| 17 | Verification | none: no CI, no tests, no eval | repo: none exists | CI rounds; a `dbt_ci` job with `state:modified+`, defer and clone; DAG import check |
| 18 | Serving | Cube models read by Looker Studio, with their own metric formulas | repo | removed; Sigma on gold |
| 19 | Serving | `report/daily_report.py`, email and chat, with its own metric formulas | repo | the same report reading Snowflake, HTML with inline CSS, Slack card |
| 20 | Serving | no agent and no governed access for one | requirement | semantic view behind the Snowflake-managed MCP server with one read-only SQL tool, per-person sign-in; the analyst plugin |

The history of the three kitchen tables is carried once from legacy bronze into `RAW.KITCHEN_HISTORY`. It is data and not a component, so no row holds it. The history export leaves out `customer_phone`, so the column is null in every history row of `RAW.KITCHEN_HISTORY.ORDERS`, and that is a known difference.

The knowledge base, the golden cases, the CI tools and the data generator are not migrated, because the legacy never had them. They stay in this repo, and the SQL of the knowledge base and golden cases is ported to Snowflake.
