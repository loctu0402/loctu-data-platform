# Architecture

The platform is moving from plain SQL scripts on BigQuery to dbt on Snowflake. The migration takes the business rules out of the scripts, puts them in one core and puts ports around that core.

A file or folder marked † is planned and is not in this repo yet. Of the target, the repo holds the Snowflake setup scripts, the warehouse clients, the raw loader and the history export, and none of them has run on a warehouse; the ops sheet and public feed fetchers are here too, and the other target adapters are planned.

## Why migrate

The old stack has four pains. They come from how it was built, not from BigQuery.

| Pain today | Where it comes from | What fixes it |
|---|---|---|
| A wrong number is found by a reader | Hand-written SQL with no tests, no lineage and no contracts | dbt models with contracts and tests |
| The load breaks when a source adds or renames a column | A hand-written loader | A managed connector for the database, and for the rest a loader with fixed raw tables, where a changed column stops the load at the append |
| Two dashboards show two values for one metric | The metric logic is written inside each dashboard and report | One definition in the knowledge base (KB), and a semantic view generated from it |
| Access means another copy of the data | A dataset is copied per team | Row and column rules on one table |

All four could be fixed on BigQuery. dbt runs on BigQuery, managed connectors load into it, and it has its own row and column rules.

The warehouse changes for an organisational reason: the client standardises on Snowflake, dbt and Fivetran. One stack means one set of skills, contracts and reviews. This design takes that decision as given.

Three things get simpler on the target, and the design uses each one. One statement clones a whole database, which gives the test stack a copy of production every night. Each workload gets its own warehouse with a credit monitor as a hard cap. A semantic view behind the vendor-managed MCP server lets an agent read governed metrics without a server to host.

Stay on BigQuery, and modernise in place with dbt, when most of these are true:

- The company already runs on that cloud.
- The team knows BigQuery.
- The load is sparse and ad hoc, so paying per query with no idle cost fits.
- No company-wide decision asks for another stack.

## The legacy

The legacy is plain SQL scripts run by Airflow on BigQuery, with a hand loader, no dbt and no tests. It has its own repo, `airflow-bigquery-legacy` †, which is not written yet.

The dbt models for BigQuery that are in this repo today are not the legacy. Their logic is the source for the legacy scripts. Their layered shape is the end state on Snowflake.

## Order of the work

dbt and Snowflake arrive together, in two gated steps, so that each comparison changes one thing. Step one turns every legacy script into one dbt model on Snowflake, with only the dialect changed. Step two refactors those models into staging, intermediate and marts, with contracts and tests.

| Order | What it costs | When it is the right call |
|---|---|---|
| Together, in two gated steps (chosen) | Every job is written twice, and the first version is removed at cutover | The legacy is hand-written SQL and the target stack is already decided |
| The SQL moves to Snowflake first, dbt comes later | A script runner and a schedule are built on Snowflake and then thrown away. The new warehouse starts with the old pains. | The old warehouse must be left by a fixed date, with no time to teach the team dbt before it |
| dbt on BigQuery first, Snowflake later | Two full rounds of comparison, a second rewrite of the dialect and a longer bill for the old warehouse | The date of the warehouse move is not certain. Tests and lineage then pay off at once. |

## Core, ports and adapters

A port is a contract the core states once. An adapter is one tool that fulfils it. Driving adapters call into the core. Driven adapters are what the core needs underneath.

The legacy has no separate core: its business rules and its tool-specific code sit in the same scripts. The migration builds the core, so the next swap is an adapter change.

```mermaid
flowchart LR
  subgraph legacy["Legacy: rules and tools in one place"]
    scripts["SQL scripts, hand loader,<br/>metric logic in reports, a dataset per team"]
  end
  subgraph driving["Driving adapters"]
    air["Airflow 3"]
    chk["dbt tests, golden eval, parity"]
    readers["Sigma, daily report,<br/>MCP server, analyst plugin"]
  end
  core["Core<br/>models, contracts, tests,<br/>knowledge base, golden cases, story"]
  subgraph driven["Driven adapters"]
    ing["Fivetran, fetchers, loader"]
    snow["Snowflake through dbt-snowflake"]
    obj["Databases, roles, warehouses, monitors"]
    pol["Row access and masking policies"]
  end
  scripts -.->|"rules extracted"| core
  air -->|"Run"| core
  chk -->|"Verification"| core
  readers -->|"Serving"| core
  core -->|"Source"| ing
  core -->|"Warehouse"| snow
  core -->|"Environment"| obj
  core -->|"Access"| pol
```

How to read it: the dotted arrow is the migration, which moves the rules into the core. Each solid arrow is a port, and a tool touches the core only through it.

The core is in this repo, and its SQL is still BigQuery SQL today:

| Part of the core | Where it is |
|---|---|
| Model names, grains, columns and their meaning | `dbt/models/silver` and `dbt/models/gold` |
| Enforced contracts on gold, the dbt tests and unit tests | `dbt/` |
| Metric definitions and gotchas | `kb/`, the knowledge base |
| Golden cases: a question, the SQL that answers it from gold and the SQL that recomputes it from silver. The two must agree for the as-of date, and no number is pinned. | `evals/golden` |
| The story the data is generated from | `ingestion/story.yml` |

The as-of date is the business day a run is for.

| Port | Side | Contract, where it is written | Legacy, with no contract | Target adapter |
|---|---|---|---|---|
| Run | driving | The chain land, freshness, build, eval, report. Every step takes `--as-of` and never reads the clock for a business day. A rerun for the same date leaves gold unchanged. | Airflow installed by hand on a Google Cloud VM. DAG `platform_daily` runs the SQL scripts through `run_sql.py` †. | Airflow 3 in Docker Compose on an Azure VM, image built in CI |
| Verification | driving | dbt tests, unit tests, `evals/golden/*.yaml` run by `tools/eval_golden.py --live --as-of`, and `tools/parity.py` † until the legacy is switched off | none: no test, no golden case | the same commands on Snowflake, and a `dbt_ci` job in CI |
| Serving | driving | Gold models with enforced contracts, listed in `dbt/models/gold/_exposures.yml`. A consumer reads gold or the semantic view and nothing below. | Cube, Looker Studio and a daily report by email and chat, each with its own metric formulas | Four readers: Sigma; the daily report; the vendor-managed MCP server, with one read-only SQL tool over the semantic view generated from the knowledge base; the analyst plugin |
| Source | driven | `dbt/models/bronze/_bronze__sources.yml`: tables, columns, a loaded-at column, freshness thresholds. Only staging models call `source()`. | The hand loader `ingestion/legacy_load.py`, full reload with `WRITE_TRUNCATE` | Fivetran for the database; `fetch_sheets.py`, `fetch_market.py` and `ingestion/load_raw.py` for the rest, append-only |
| Warehouse | driven | SQL: macros in `dbt/macros` and dbt's cross-database macros. Python: `connect`, `scalar`, `frame`, `append` in one module per engine. | BigQuery SQL written straight into the scripts | `dbt-snowflake` and `tools/sf.py`; `tools/bq.py` reads the legacy until it is switched off |
| Environment | driven | Targets in `dbt/profiles.yml`, layer schemas from `generate_schema_name`, credentials from environment variables | One Google Cloud project, datasets made by the scripts, a key file | One Snowflake account, five databases and two nightly test clones, roles, key pairs, resource monitors in `snowflake/setup/` |
| Access | driven | Who may see which rows and columns, written as expectations in `tools/check_access.py` † | A dataset per team | Roles, a masking policy, a row access policy, grants on the semantic view |

## Port rules

`tools/ports.py` reports a file that breaks one of these rules, with the fix. CI does not run it yet, because the models still hold BigQuery SQL. It joins the lint round once they are ported, so no new CI job is needed.

| Rule | What it says | What the tool reports |
|---|---|---|
| R1 | SQL that only one warehouse accepts lives in `dbt/macros`, not in a model or a test. | Under `dbt/models` or `dbt/tests`, a listed function name outside `config()`, or a cast to a listed type such as `as float64)`, also inside `config()`. |
| R2 | Only a staging model reads a source. | A model not named `stg_*` that calls `source()`. |
| R3 | An exposure depends only on gold models. | A dependency in `dbt/models/gold/_exposures.yml` that is not a gold model. |
| R4 | Only the adapter modules, `tools/sf.py` and `tools/bq.py`, import a warehouse client. | Any other Python file that imports the Snowflake or BigQuery client. |
| R5 | A model or a test never reads the clock. The date comes from `as_of()`. | A clock function under `dbt/models` or `dbt/tests`. |

## Repository layout

| Decision | Chosen over | Why |
|---|---|---|
| The legacy is a repo of its own | a folder or a tag in the target repo | A reader sees the "before" with nothing of the "after" in it. Switching it off is archiving one repo. |
| The target is one repo | a repo per tool | A change to a metric touches the model, the knowledge base, a golden case and the generated view. In one repo that is one pull request. |

This repo when the migration runs:

```text
loctu-data-platform/
  dbt/                   models, macros, tests, contracts
    models/one_to_one/ † step one, removed at cutover
  kb/                    knowledge base
  evals/                 golden cases
  snowflake/setup/       account setup scripts
  snowflake/semantic/ †  the generated semantic view
  plugin/ †              the analyst plugin
  ingestion/             generator, fetchers, load_raw.py
  report/                the daily report
  airflow/dags/          DAGs
  airflow/plugins/ †     Airflow plugins
  ops/ †                 deploy, test stack, Compose
  tools/                 checks, clients
    parity.py †          compares the two sides
    migration_gate.py †  closes a gate
    check_access.py †    access expectations
  .github/workflows/     CI/CD
  migration/ †           archived by the cutover pull request
    inventory.md †       components by port, jobs by class, write-pattern audit
    parity.yml †         what is compared with what
    export_history.py †  the one-off history export
    results/ †           one file per gate, one file per day
    cutover.md †         the runbook and the log
```

The legacy repo is simple on purpose: a metric formula is repeated wherever it is used, so that it shows the four pains. It will hold one DAG, DDL and DML scripts in `airflow/dags/sql/` †, a runner `airflow/scripts/run_sql.py` † that caps the bytes billed by each query, the hand loader, the old report, the Cube model and the old release script. It must still run correctly and be rerunnable for an as-of day, because parity compares against it. `ingestion/legacy_load.py`, `airflow/dags/platform_daily.py`, `semantic/cube/` and `deploy/` move there from this repo, and `ingestion/export_history.py` moves to `migration/` †. It holds no secret and no real company name, because it is public.

## Migration inventory

Each row names a part of the legacy stack, its port and its replacement. Under Evidence, `repo` means the legacy repo holds the file, or will once it is written. `requirement` means the platform has to do it and the legacy has no code for it.

| # | Port | Legacy on Google Cloud | Evidence | Target |
|---|---|---|---|---|
| 1 | Source | kitchen tables in Postgres, read whole each night | repo | Fivetran Free into `RAW`, by change |
| 2 | Source | wallet parquet and app event JSON in a bucket, read whole each night | repo | `load_raw.py`, every day since the last load and at least from yesterday, append-only |
| 3 | Source | the ops sheet exists and the legacy does not load it | requirement for the sheet; repo: no script reads it | `fetch_sheets.py` then `load_raw.py` into `RAW.OPS` |
| 4 | Source | no outside data | requirement | `fetch_market.py` then `load_raw.py` into `RAW.MARKET`, every daily snapshot since the last load and at least from yesterday, added after cutover |
| 5 | Environment | one project with three bronze datasets, `silver` and `gold`; scripts and the loader create the tables; no development copy | repo | databases `RAW`, `ANALYTICS`, `ANALYTICS_STAGING`, `ANALYTICS_DEV`, `ANALYTICS_CI`, `ANALYTICS_TEST` |
| 6 | Environment | service account key file | repo names the variable, not the key | key pair per service user, one role per job |
| 7 | Environment | `run_sql.py` † sets `maximum_bytes_billed` on every query | repo | X-Small warehouses with `auto_suspend = 60` and `auto_resume`, a statement timeout, resource monitors |
| 8 | Warehouse | BigQuery SQL written by hand in DDL and DML scripts | repo | `dbt-snowflake`; ANSI SQL, cross-database macros, project macros |
| 9 | Warehouse | no golden cases | repo: none exists | golden SQL in Snowflake dialect with `date '{as_of}'` |
| 10 | Warehouse | the BigQuery client imported in the loader, the SQL runner and the report | repo | `tools/sf.py`; `tools/bq.py` only until the legacy is switched off |
| 11 | Warehouse | `fct_orders` deleted and inserted for three days back, other tables by day, `dim_account` merged by key | repo | first the same write pattern; then `fct_orders` merged on `order_id`, with the lookback as a var and a test that names late deliveries |
| 12 | Access | a dataset per team, IAM per dataset | requirement | roles per persona, masking on `customer_phone`, row access per kitchen |
| 13 | Run | DAG `platform_daily`, schedule `30 0 * * *`, 2 retries, one full reload a day, then the SQL scripts | repo | `platform_daily` with dbt, plus `orders_intraday` three times a day |
| 14 | Run | Airflow on a VM, installed by hand with pip, released by `deploy/sync_release.sh` | repo for the script | Docker Compose, image built in CI, deployed by OIDC and Run Command, a test stack |
| 15 | Run | no cleanup task and no backup of the Airflow database | repo: none exists | a `maintenance` DAG: `airflow db clean`, log cleanup, nightly `pg_dump`, disk check |
| 16 | Run | chat alert on task failure, a callback set inside the DAG file | repo | a listener plugin for every DAG: one message per failed task after its retries, one for a run that failed without one, one on recovery; Healthchecks.io on a missed run |
| 17 | Verification | no CI, no tests, no eval | repo: none exists | CI rounds; a `dbt_ci` job with `state:modified+`, defer and clone; DAG import check |
| 18 | Serving | Cube models read by Looker Studio, with their own metric formulas | repo | removed; Sigma on gold |
| 19 | Serving | `report/daily_report.py`, email and chat, with its own metric formulas | repo | the same report reading Snowflake, HTML with inline CSS, Slack card |
| 20 | Serving | no agent and no governed access for one | requirement | semantic view behind the Snowflake-managed MCP server with one read-only SQL tool, per-person sign-in; the analyst plugin |

The history of the three kitchen tables is carried once from legacy bronze into `RAW.KITCHEN_HISTORY`. It is data and not a component, so no row holds it. The history export leaves out `customer_phone`, so the column is null in every history row of `RAW.KITCHEN_HISTORY.ORDERS`, and that is a known difference.

The knowledge base, the golden cases, the CI tools and the data generator are not migrated, because the legacy never had them. They stay in this repo, and the SQL of the knowledge base and golden cases is ported to Snowflake.

### Jobs

No job is moved because it exists. Keep means one job becomes one final model. Merge means one definition replaces several copies of the same logic. Split means several models replace one job. Retire means a standard tool or nothing replaces it. The scripts belong to the legacy repo.

| Legacy job | Class | Target | Why |
|---|---|---|---|
| `ingestion/legacy_load.py`, seven tables | retire | Fivetran and `load_raw.py` | A full reload each night has no history and breaks on a schema change. |
| `account_day.sql` † | split | `stg_wallet__accounts`, `stg_wallet__transactions`, `util_calendar`, `int_wallet__account_day` | One script cleans, joins the calendar and computes balances. |
| `fct_orders.sql` † | split | `stg_kitchen__orders`, `stg_kitchen__deliveries`, `int_kitchen__orders_enriched`, `fct_orders` | One script cleans, joins and measures. |
| `agg_kitchen_daily.sql` † | keep | `agg_kitchen_daily` | It reads one table and has one grain. |
| `fct_savings_daily.sql` † | split | `stg_wallet__daily_rates`, `fct_savings_daily` | Cleaning of the rates moves to staging. |
| `agg_savings_flow_daily.sql` † | keep | `agg_savings_flow_daily` | Its own cleaning is dropped; it reads the shared staging model. |
| `fct_deposit_funnel_daily.sql` † | split | `stg_app__events`, `fct_deposit_funnel_daily` | The local day of an event is computed once, in staging. |
| `dim_account.sql` † | keep | `dim_account` | `user_id` becomes the hashed `user_key` in step two, because gold holds no raw person identifier. |
| Metric formulas in the report and the two Cube files | merge | the knowledge base metrics and the semantic view | The same rate is written in more than one place. |
| `report/daily_report.py`, sending the report | keep | the same report on Snowflake | Same reader, same number. |

## Migration method

Apart from the history export and load, the migration tooling in this section is not built yet.

### One change per comparison

Each gate compares two things that differ in one way, so a wrong number has one place to look.

| Gate | What is new | What stays the same | Compared with |
|---|---|---|---|
| Raw | the loaders | the sources, the as-of date | legacy bronze |
| One-to-one | the engine, and dbt as the tool that runs the SQL | the logic, the grain, the write window | the legacy table for the same as-of |
| Layered | the shape, with contracts and tests | the engine, the input | the output of the one-to-one model |
| Serving | the reader | gold | the numbers of the legacy report |

A one-to-one model changes only the dialect. A mistake in the legacy logic is copied, listed and fixed in step two, because a fix made during the move would hide a mistake of the move. These models read raw and may hold warehouse SQL, so their folder is exempt from R1 and R2 until it is removed.

### Parity configuration

One file, `migration/parity.yml` †, says what is compared with what: the layer, the legacy table, the target model, the key, each compared column with its measure (`sum` or `distinct`), the tolerance and every known difference with its reason. One tool reads it, so a skipped column is a reviewed line and not a hidden exception in code.

The own tool was chosen over dbt's `audit_helper` package, because the package compares two relations inside one warehouse, and the left side here is in BigQuery. `audit_helper` is the better choice when both sides are in one warehouse and row-level differences are needed, as at the layered gate.

### Seed and write-pattern audit

Both sides start from the same state. The history load fills the database history from legacy bronze at a cut date. The loader loads every file partition up to that date. Both sides are built from the first day of the story, 2026-06-01, because a balance is a running total and a different first day changes every later balance.

The write pattern of each legacy script is audited before its model is written. The delete or merge predicate decides the dbt materialization, strategy, unique key and lookback. A matching row count would not prove this: two tables can agree today and drift tomorrow.

### Four gates

```mermaid
flowchart LR
  inv["Inventory and seed"] --> g1{"Raw"}
  g1 --> one["One-to-one models"] --> g2{"One-to-one"}
  g2 --> lay["Layered models"] --> g3{"Layered"}
  g3 --> srv["Semantic view and dashboard"] --> g4{"Serving"}
  g3 --> par["Parallel run, 14 clean days"]
  g4 --> cut["Cutover"]
  par --> cut --> grd["Daily guards"]
```

How to read it: each diamond is a gate, and nothing after it is measured until it is closed. Cutover needs the last gate and the 14 clean days.

A gate is closed only when `tools/migration_gate.py` † has written its result file with zero open lines. An open line is a compared measure that differs and has no known difference in the configuration. A sentence in a report was rejected as proof, because it cannot be rerun.

| Gate | Result file | Must hold |
|---|---|---|
| Raw | `migration/results/raw.json` † | the distinct keys of each source table are equal |
| One-to-one | `migration/results/one_to_one.json` † | counts equal, sums within 0.5 percent, per legacy table |
| Layered | `migration/results/layered.json` † | counts and sums equal, per final model that has a legacy table |
| Serving | `migration/results/serving.json` † | each metric that both sides serve agrees within 0.5 percent |

Each file records the as-of date, the commit, the time and both values of every line. The tool does not measure a gate while the gate below it has open lines. A change to a model or to the configuration runs its gate again, and the gates above it.

When a table differs, the legacy SQL is first rerun at the same as-of into a scratch dataset. If the rerun and the stored table differ, the rerun is the reference and the finding is logged. What is left between the reference and the target becomes either a fix or a known difference with its reason.

### Daily parallel run

Both pipelines build every day, and every report and dashboard stays on the legacy. The exit is 14 consecutive clean days, each a daily file with zero open lines in every closed gate. A failed day restarts the count after the fix. Real days are used because a replay cannot show a late feed, a slow night or a broken schedule. A demonstration replays 14 past as-of dates.

### Cutover and fallback

Cutover happens between two nightly runs, kitchen first because it carries the headline metric and the dashboard, then savings. The legacy report stops, the target report starts, and the dashboard and MCP server open to their readers.

The legacy keeps building every night for seven clean days as the fallback. Roll back when the target fails twice for a reason the legacy does not have and no fix lands within two hours. The rollback is the same switches in reverse, and it is rehearsed once. Gold model names do not change, so a consumer changes its connection and not its query.

The legacy is shut down when no code on `main` names it and no reader used it during the fallback period. That is the point of no return.

### Guards after cutover

Parity ends with the legacy, so three dbt tests take over in the nightly build. This was chosen over keeping the parity tool, because dbt already runs, alerts and blocks the report.

| Guard | What must hold |
|---|---|
| Duplicate keys | the key of every staging model and the grain of every mart are unique; raw may repeat, because it is append-only |
| Day gaps | no day is missing from the file loads, staging or marts |
| Totals that tie | rows carry from raw to staging to marts without loss, and the balance moves only by the flows |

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
- 2026-12-27, https://cloud.google.com/bigquery/docs/row-level-security-intro: row access policies are defined on a table and filter its rows per reader.
- 2026-12-27, https://cloud.google.com/bigquery/docs/column-data-masking-intro: a masking rule reaches a column through a data policy on a policy tag, or directly on the column, and is applied at query time by the reader's role.
- 2026-12-27, https://cloud.google.com/bigquery/docs/introduction: the page speaks of querying terabytes in seconds and petabytes in minutes.
- 2026-12-27, https://docs.snowflake.com/en/sql-reference/sql/create-clone: one statement clones a database, a schema or a table.
- 2026-12-27, https://docs.snowflake.com/en/sql-reference/sql/alter-account: ALTER ACCOUNT SET RESOURCE_MONITOR names the monitor for all warehouses, and ACCOUNTADMIN runs it.
- 2026-12-27, https://docs.snowflake.com/en/user-guide/resource-monitors: an account monitor and a warehouse monitor can both exist, whichever reaches its suspend threshold first suspends the warehouse, and a warehouse has at most one monitor below the account level.
- 2026-12-27, https://docs.snowflake.com/en/sql-reference/sql/alter-resource-monitor: ALTER RESOURCE MONITOR SET CREDIT_QUOTA changes the quota without affecting the credits used to date.
- 2026-12-27, https://docs.snowflake.com/en/sql-reference/sql/grant-ownership: COPY CURRENT GRANTS keeps the outbound grants and MANAGE GRANTS allows it; the statement fails if existing grants are neither copied nor revoked.
- 2026-12-27, https://docs.snowflake.com/en/sql-reference/sql/grant-privilege: CREATE DATABASE is granted ON ACCOUNT, and future grants in a database need MANAGE GRANTS.
- 2026-12-27, https://docs.snowflake.com/en/developer-guide/python-connector/python-connector-api: with quote_identifiers False, write_pandas does not double-quote identifiers. The page does not document use_logical_type.
- 2026-12-27, the installed snowflake-connector-python 5.4.0 source, `snowflake/connector/_internal/write_pandas_operation.py`: use_logical_type sets USE_LOGICAL_TYPE in the file format of the load, and without it a time-zone-aware column raises a warning that it may not round-trip.
- 2026-12-27, https://docs.snowflake.com/en/sql-reference/sql/create-warehouse: size, auto suspend, auto resume, initially suspended and the statement timeout.
- 2026-12-27, https://docs.snowflake.com/en/user-guide/cost-understanding-compute: per-second billing with a 60-second minimum at each start.
- 2026-12-27, https://docs.snowflake.com/en/sql-reference/sql/create-resource-monitor: quota, frequency with a start time, triggers, account administrators only.
- 2026-12-27, https://docs.snowflake.com/en/sql-reference/sql/alter-warehouse: only ACCOUNTADMIN assigns a warehouse to a monitor.
- 2026-12-27, https://docs.snowflake.com/en/sql-reference/sql/create-user: TYPE = SERVICE, RSA_PUBLIC_KEY, default role, warehouse and secondary roles.
- 2026-12-27, https://docs.snowflake.com/en/sql-reference/sql/use-secondary-roles: NONE turns secondary roles off.
- 2026-12-27, https://docs.snowflake.com/en/developer-guide/python-connector/python-connector-connect: key-pair sign-in with private_key_file.
