# Migration inventory

Each row names a part of the legacy stack, its port and its replacement. Under Evidence, `repo` means [the legacy repo](https://github.com/loctu0402/airflow-bigquery-legacy) holds the file. `requirement` means the platform has to do it and the legacy has no code for it. The ports are described in [docs/architecture.md](../docs/architecture.md).

## Components

| # | Port | Legacy on Google Cloud | Evidence | Target |
|---|---|---|---|---|
| 1 | Source | kitchen tables in Postgres, read whole each night | repo | Fivetran Free into `RAW`, by change |
| 2 | Source | wallet parquet and app event JSON in a bucket, read whole each night | repo | `load_raw.py`, every day since the last load and at least from yesterday, append-only |
| 3 | Source | the ops sheet exists and the legacy does not load it | requirement for the sheet; repo: no script reads it | `fetch_sheets.py` then `load_raw.py` into `RAW.OPS` |
| 4 | Source | no outside data | requirement | `fetch_market.py` then `load_raw.py` into `RAW.MARKET`, added after cutover; `agg_demand_factors_daily` and `dim_date` read it and build while it is empty |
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

## Jobs

No job is moved because it exists. Keep means one job becomes one final model. Merge means one definition replaces several copies of the same logic. Split means several models replace one job. Retire means a standard tool or nothing replaces it. The scripts belong to the legacy repo.

| Legacy job | Class | Target | Why |
|---|---|---|---|
| `legacy_load.py`, seven tables | retire | Fivetran and `load_raw.py` | A full reload each night has no history and breaks on a schema change. |
| `account_day.sql` | split | `stg_wallet__accounts`, `stg_wallet__transactions`, `util_calendar`, `int_wallet__account_day` | One script cleans, joins the calendar and computes balances. |
| `fct_orders.sql` | split | `stg_kitchen__orders`, `stg_kitchen__deliveries`, `int_kitchen__orders_enriched`, `fct_orders` | One script cleans, joins and measures. |
| `agg_kitchen_daily.sql` | keep | `agg_kitchen_daily` | It reads one table and has one grain. |
| `fct_savings_daily.sql` | split | `stg_wallet__daily_rates`, `fct_savings_daily` | Cleaning of the rates moves to staging. |
| `agg_savings_flow_daily.sql` | keep | `agg_savings_flow_daily` | Its own cleaning is dropped; it reads the shared staging model. |
| `fct_deposit_funnel_daily.sql` | split | `stg_app__events`, `fct_deposit_funnel_daily` | The local day of an event is computed once, in staging. |
| `dim_account.sql` | keep | `dim_account` | `user_id` becomes the hashed `user_key` in step two, because gold holds no raw person identifier. |
| Metric formulas in the report and the two Cube files | merge | the knowledge base metrics and the semantic view | The same rate is written in more than one place. |
| `report/daily_report.py`, sending the report | keep | the same report on Snowflake | Same reader, same number. |

## Write patterns

The predicate is the one in the legacy script, and it decides the dbt settings. `@first_day` is set only for a backfill, so a daily run counts its window back from the as-of. A day that is deleted and gets no new row is empty in the legacy, but `delete+insert` in dbt deletes only the days that are in the new rows.

| Script | Predicate | Strategy | Unique key | Lookback | Empty day |
|---|---|---|---|---|---|
| `account_day.sql` | `where date_day between coalesce(@first_day, @as_of) and @as_of` | `delete+insert` | `date_day` | none | Legacy: the day is left empty. Target: its old rows stay. |
| `agg_kitchen_daily.sql` | `where date_day between coalesce(@first_day, date_sub(@as_of, interval 3 day)) and @as_of` | `delete+insert` | `date_day` | 3 days | Legacy: a day with no order is left empty. Target: its old rows stay. |
| `agg_savings_flow_daily.sql` | `where date_day between coalesce(@first_day, @as_of) and @as_of` | `delete+insert` | `date_day` | none | Legacy: a day with no successful cash in or cash out is left empty. Target: its old rows stay. |
| `dim_account.sql` | `on dim_account.account_id = account_state.account_id` | `merge` | `account_id` | none | Neither side deletes. An account that leaves the source keeps its old row. |
| `fct_deposit_funnel_daily.sql` | `where date_day between coalesce(@first_day, @as_of) and @as_of` | `delete+insert` | `date_day` | none | Legacy: a day with no event is left empty. Target: its old row stays. |
| `fct_orders.sql` | `where order_date between coalesce(@first_day, date_sub(@as_of, interval 3 day)) and @as_of` | `delete+insert` | `order_date` | 3 days | Legacy: a day with no order is left empty. Target: its old rows stay. |
| `fct_savings_daily.sql` | `where date_day between coalesce(@first_day, @as_of) and @as_of` | `delete+insert` | `date_day` | none | Legacy: a day with no account row is left empty. Target: its old row stays. |

## Legacy mistakes copied on purpose

The one-to-one models copy these, so that a difference at their gate can only come from the move. The last column says what the layered models do. Where they differ, the layered gate shows a difference in the case the row names, and this table is where it is explained.

| Script | What it does | What a reader sees | Layered models |
|---|---|---|---|
| `account_day.sql` | It computes every balance from all transactions but writes only the as-of day. | A transaction that arrives a day late is in the later balances and in no day's cash in or cash out, so the balance moves without a flow. The story has no late transaction. | Changed. `int_wallet__account_day` writes the as-of day and `lookback_days` before it, which is three days. A transaction that arrives or changes up to three days late is booked on its own day. The cash and interest columns then differ on that day only. `end_balance`, `is_funded` and `lifecycle_state` can differ from that day up to the day before the run that loads the row. When it is the first deposit of an account, `first_funded_date` in `dim_account` differs too. `assert_aum_moves_only_by_flows` reports a later one. |
| `fct_savings_daily.sql`, `agg_savings_flow_daily.sql`, `fct_deposit_funnel_daily.sql` | They write only the as-of day. | A transaction or an app event that arrives or changes a day late is never counted on its day. The story has none. | Changed. The three models write the same window. The flow and funnel tables differ on the day of the late row only. In `fct_savings_daily` the flows differ on that day only, and the balance, funded and lifecycle columns can differ up to the day before the run that loads the row. |
| `account_day.sql` | Its calendar starts on the day of the first transaction. | `account_day` and `fct_savings_daily` have no row before that day. In the story it is 1 June 2026. | Changed. `util_calendar` starts on `calendar_start`, which the dbt project sets to the same 1 June 2026, so no row differs here. With a first transaction after `calendar_start`, the layered models have extra days with a balance of 0. With one before it, they leave those days out, and the transactions on them are in no balance. |
| `account_day.sql`, `agg_savings_flow_daily.sql` | The first starts an account on its opening day, the second does not look at the opening day. | A transaction dated before the opening day counts in the flow table and never in the balance. The story has none. | Kept. Such a row is a fault in the source, and a rule that moves or drops it would hide the fault. `assert_cube_total_row_matches_fact` reports a cash in when `fct_savings_daily` has other cash in on that day, because it skips a day without any. No test reports it on a day without other cash in, or for cash out. |
| `dim_account.sql` | It merges by account and never deletes. | After a rerun for an earlier as-of, the accounts opened after that day are still in the table. | Changed. `dim_account` is built again on every run with the accounts opened up to the as-of, so after such a rerun it has fewer rows than the one-to-one model. |
| `fct_orders.sql` | It rewrites the as-of day and three days before it. | A delivery or a status that arrives later than that is never stored. | The window is kept, as `lookback_days`. `assert_late_deliveries_are_inside_the_lookback` names a completed order older than the window that has no delivery. The write is now a merge on `order_id`, which deletes nothing, so an order deleted in the source inside the window stays in `fct_orders` and `agg_kitchen_daily` and leaves the one-to-one models. `assert_staging_orders_match_fact` reports its day. |
| `fct_orders.sql`, `agg_kitchen_daily.sql` | A completed order whose delivery row has not arrived has no `is_on_time`, and the daily table still counts it as completed. | The on-time rate and the average delivery time of the last days are too low until the delivery arrives. | Kept. `is_on_time` stays null and the order counts as completed. |
| `fct_orders.sql` | It rounds the stored minutes to one decimal and compares the unrounded minutes with 35. | An order delivered in 35 minutes and 2 seconds shows 35.0 minutes and is not on time. | Kept. The 35 minutes are now `on_time_minutes`. |
