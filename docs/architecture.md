# Architecture

The platform is moving from plain SQL scripts on BigQuery to dbt on Snowflake. The migration takes the business rules out of the scripts, puts them in one core and puts ports around that core.

A file or folder marked † is planned and is not in this repo yet. Of the target, the repo holds the dbt profile for Snowflake, the one-to-one models, the Snowflake setup scripts with the access policies, the generated semantic views, the analyst plugin, the warehouse clients, the raw loader, the history export and the two parity tools. It also holds the ops sheet and public feed fetchers, the step that starts the Fivetran sync, the daily report, and the Airflow stack with its six DAGs and its alerts. None of it has run on a warehouse. CI builds the Airflow image and loads the DAG files in it, but no task of a DAG has run and the stack has never been started. The deploy workflow, its script and the test stack are in the repo and have not run. The dashboard is specified and not built.

## Why migrate

The old stack has four pains. They come from how it was built, not from BigQuery.

| Pain today | Where it comes from | What fixes it |
|---|---|---|
| A wrong number is found by a reader | Hand-written SQL with no tests, no lineage and no contracts | dbt models with contracts and tests |
| The load breaks when a source adds or renames a column | A hand-written loader | A managed connector for the database, and for the rest a loader with fixed raw tables, where a changed column stops the load at the append |
| Two dashboards show two values for one metric | The metric logic is written inside each dashboard and report | One definition in the knowledge base (KB), and semantic views generated from it |
| Access means another copy of the data | A dataset is copied per team | Row and column rules on one table |

All four could be fixed on BigQuery. dbt runs on BigQuery, managed connectors load into it, and it has its own row and column rules.

The warehouse changes for an organisational reason: the client standardises on Snowflake, dbt and Fivetran. One stack means one set of skills, contracts and reviews. This design takes that decision as given.

Three things get simpler on the target, and the design uses each one. One statement clones a whole database, which gives the test stack a copy of production every night. Readers get their own compute: `PLATFORM_MCP_WH` serves the MCP server and Sigma, and `PLATFORM_WH` the pipeline, the loaders, CI and developers. An account monitor of 20 credits a month covers both warehouses, and `PLATFORM_MCP_WH` has its own monitor of 5. A monitor at its limit lets running statements finish and then suspends, so the spend can pass the limit a little. At 75 percent each monitor sends a notice, which reaches only the account administrators who turned on these notifications. A semantic view behind the vendor-managed MCP server lets an agent read governed metrics without a server to host.

Stay on BigQuery, and modernise in place with dbt, when most of these are true:

- The company already runs on that cloud.
- The team knows BigQuery.
- The load is sparse and ad hoc, so paying per query with no idle cost fits.
- No company-wide decision asks for another stack.

## The legacy

The legacy is plain SQL scripts run by Airflow on BigQuery, with a hand loader, no dbt and no tests. It has its own repo, [`airflow-bigquery-legacy`](https://github.com/loctu0402/airflow-bigquery-legacy).

The silver and gold models in this repo are not the legacy. Their logic was the source for the legacy scripts. Their layered shape is the end state on Snowflake.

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

The core is in this repo. dbt targets Snowflake. Every silver and gold model is Snowflake SQL, and none has been built on a warehouse yet:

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
| Run | driving | The chain land, freshness, build, eval, report. Every step takes `--as-of` and never reads the clock for a business day. A rerun for the same date leaves gold unchanged. | Airflow installed by hand on a Google Cloud VM. DAG `platform_daily` runs the SQL scripts through `run_sql.py`. | Airflow 3 in Docker Compose on an Azure VM, image built in CI |
| Verification | driving | dbt tests, unit tests, `evals/golden/*.yaml` run by `tools/eval_golden.py --live --as-of`, the same cases answered by a model with `--agent`, and `tools/parity.py` until the legacy is switched off | none: no test, no golden case | the same commands on Snowflake, and a `dbt_ci` job in CI |
| Serving | driving | Gold models with enforced contracts, listed in `dbt/models/gold/_exposures.yml`. A consumer reads gold or a semantic view and nothing below. | Cube, Looker Studio and a daily report by email and chat, each with its own metric formulas | Four readers: Sigma; the daily report; the vendor-managed MCP server, with one read-only SQL tool over the two semantic views generated from the knowledge base; the analyst plugin |
| Source | driven | `dbt/models/bronze/_bronze__sources.yml`: tables, columns, a loaded-at column, freshness thresholds. Only staging models call `source()`, and the one-to-one models until cutover. | The hand loader `legacy_load.py`, full reload with `WRITE_TRUNCATE` | `supabase/migrations/` for the schema of the database and Fivetran for its rows; `fetch_sheets.py`, `fetch_market.py` and `ingestion/load_raw.py` for the rest, append-only |
| Warehouse | driven | SQL: macros in `dbt/macros` and dbt's cross-database macros. Python: `connect`, `scalar`, `frame`, `append` in one module per engine. | BigQuery SQL written straight into the DDL and DML scripts | `dbt-snowflake` and `tools/sf.py`; `tools/bq.py` reads the legacy until it is switched off |
| Environment | driven | Targets in `dbt/profiles.yml`, layer schemas from `generate_schema_name`, credentials from environment variables | One Google Cloud project, datasets made by the DDL scripts, a key file | One Snowflake account, five databases and two nightly test clones, roles, key pairs, resource monitors in `snowflake/setup/` |
| Access | driven | Who may see which rows and columns, written as expectations in `tools/check_access.py` | A dataset per team | Roles, a masking policy, a row access policy, grants on the semantic views |

## Port rules

`tools/ports.py` reports a file that breaks one of these rules, with the fix. The lint round runs it, so it needs no CI job of its own.

| Rule | What it says | What the tool reports |
|---|---|---|
| R1 | SQL that only one warehouse accepts lives in `dbt/macros`, not in a model or a test. | Under `dbt/models` or `dbt/tests`, a listed function name outside `config()`, except a Jinja `if`, or a cast to a listed type such as `as float64)`, also inside `config()`. `dbt/models/one_to_one` is exempt until cutover. |
| R2 | Only a staging model reads a source. | A model not named `stg_*` that calls `source()`. `dbt/models/one_to_one` is exempt until cutover. A test under `dbt/tests` may read a source: two compare the raw keys with staging, and one compares the load log with the calendar. |
| R3 | An exposure depends only on gold models. | A dependency in `dbt/models/gold/_exposures.yml` that is not a gold model. |
| R4 | Only the adapter modules, `tools/sf.py` and `tools/bq.py`, import a warehouse client. | Any other Python file that imports the Snowflake or BigQuery client. |
| R5 | A model or a test never reads the clock. The date comes from `as_of()`. | A clock function, or dbt's `run_started_at`, under `dbt/models` or `dbt/tests`. |

A warehouse-only function lives in one macro, such as `local_date` for the local day and `hash_key` for a hashed id. A change of warehouse then edits that macro and not the models that call it. `hash_key` reads its salt from `DBT_HASH_SALT`: without one, `prod` and `staging` stop with an error that names the variable, and every other target uses a development salt. That salt is public, and people read the key beside the last three digits of the phone in both builds, so the full number could be found by trying the 100,000 that are left.

## Access

Two policies and the grants decide who reads what. `snowflake/setup/07_governance.sql` creates the policies, and the dbt macro `apply_policies` attaches them and grants the tables at the end of every run on `prod` and `staging`. None of it has run on an account yet.

| Role | Customer phone | Rows per kitchen | Savings | Silver and raw |
|---|---|---|---|---|
| `PLATFORM_ANALYST` | the last three digits | all | yes | no |
| `PLATFORM_PII_READER` | the full number | all | yes | no |
| `PLATFORM_KITCHEN_PARTNER` | the last three digits | its own kitchen, without the `'all'` rows | no | no |
| `PLATFORM_TRANSFORMER`, which builds production | the full number | all | yes | yes |
| `PLATFORM_CI`, which builds staging and the CI database | the full number | all | yes | yes |
| `PLATFORM_DEVELOPER`, which builds dev | the full number in `RAW` and in its own dev tables | no grant on `ANALYTICS` | from `RAW` only | `RAW` only |

The two build roles are on the list of the mask because a role that sees stars writes stars into the next table. `customer_key` would then be the hash of the stars, and all customers with the same last three digits would become one. Both roles read the phone in `RAW` already.

A partner reads five tables: `fct_orders`, `agg_kitchen_daily`, `agg_kitchen_target_monthly`, `dim_kitchen` and `dim_date`. `dim_kitchen` has no row policy, so a partner sees the zone and the opening day of every kitchen.

| Choice | Chosen over | Why |
|---|---|---|
| The macro grants the tables after it has set the policies | grants in the setup script, or grants on future tables | dbt replaces most tables, and a replaced table loses its policies and grants. Granting last means no persona role reads a table before its policy is on. The two build roles can, and they read the full number anyway. The price is that such a table is closed to people until the run ends. |
| The macro skips `dev` | the same policies on every target | A developer builds as `PLATFORM_DEVELOPER`, which neither policy lets through, so the next model would read no rows. Dev tables hold full phone numbers, which that role reads in `RAW` too. |
| Load health has a view of its own, `LOAD_HEALTH` | its columns in `KITCHEN_REVENUE` | It covers the wallet and app feeds too, and a partner reads only the kitchen tables. A partner gets no answer from `LOAD_HEALTH`, and the assistant says that it could not check the loads. |
| A semantic view runs with the rights of its caller | the rights of its owner | A reader of the view also needs the grant on the tables, so the view cannot open a table before its policy is on. Snowflake lists this option as a preview. |
| The MCP server has one read-only SQL tool | an agent or an analyst tool on the server | The statement runs as the person who signed in, under the same policies, and no model runs on the server. |
| The analyst plugin holds the address of the server alone | a shared token in the plugin | A shared token makes every caller the same user, so the row rules and the query history would no longer tell people apart. |
| The plugin has no version number | a number raised by hand at each release | Claude Code then takes the commit as the version, so a new glossary reaches people without a release. With a number, they keep the old copy until someone raises it. The price is a warning from `claude plugin validate`. |

Snowflake asks for the database role `CORTEX_AGENT_USER` or `CORTEX_USER` from anyone who uses the SQL tool, so the three persona roles hold the narrower `CORTEX_AGENT_USER`. That role also lets its holder call the vendor's agents outside the server, on the account's bill and outside the warehouse monitors. An agent cannot run without a model, so `08_semantic_view.sql` first closes every Cortex model: it revokes the application role `CORTEX-MODEL-ROLE-ALL` from everyone and sets `CORTEX_MODELS_ALLOWLIST` to `'None'`. The SQL tool names no model. `ACCOUNTADMIN` still reaches every model, by the vendor's design.

| Other limit | Why it was not chosen |
|---|---|
| A credit quota per user | It allows one credit at least, acts minutes after the spend, and a user it blocks could lose the SQL tool too, which runs through the same agents API |
| A resource budget for agents | It covers one agent object that carries a tag, and it can take up to eight hours to act |

The script also takes `CORTEX_USER` from everyone. The AI functions need the privilege `USE AI FUNCTIONS`, which everyone has by default, and either `CORTEX_USER` or `AI_FUNCTIONS_USER`. Two functions stay open with the privilege alone, `AI_AGG` and `AI_SUMMARIZE_AGG`, and the closed models stop those.

`SIGMA_SVC` holds `PLATFORM_ANALYST`, so it reads gold with savings, staging gold and the semantic views, and it holds the right to call the MCP server and the Cortex role under the limit above.

Two limits guard the cost of a query:

| Limit | Where it is set | Who it covers |
|---|---|---|
| 30 seconds per statement | `PLATFORM_MCP_WH` | Every query on that warehouse, Sigma's included, because `SIGMA_SVC` uses it by default |
| 1,000 rows per answer | the users `DEMO_ANALYST`, `DEMO_PII` and `DEMO_PARTNER_K03` | Those three alone. `SIGMA_SVC` and `PLATFORM_SVC` have no row limit, and the timeout is what stops them on `PLATFORM_MCP_WH` |

The query history holds the text of each statement, and so the salt of `hash_key`. The roles that can read it are `ACCOUNTADMIN`, `SYSADMIN` as the owner of the warehouses, and the user who ran the statement. No script grants the history to another role. Three grants would open it: imported privileges on the `SNOWFLAKE` database, the database role `GOVERNANCE_VIEWER`, and `MONITOR` or `OPERATE` on a warehouse. The owner checks once that `PUBLIC` holds none of them, and the README names the rows to look for. A session of `PLATFORM_SVC` sees that user's own statements whatever role it takes, so people sign in as themselves and never as the service user.

`tools/check_access.py` reads as each persona role and fails when one of these does not hold:

- The analyst and the partner read masked phones in `fct_orders`, and the phone reader reads full ones.
- The partner reads kitchen K03 alone in `fct_orders` and in `agg_kitchen_daily`.
- The analyst reads `fct_savings_daily`, and the partner is refused on it.
- Each persona role reads `CORTEX_MODELS_ALLOWLIST` as `'None'` and lists no Cortex model.

An empty list of models is no proof by itself, because Snowflake shows a role only the models it was granted and says nothing about the rest. The owner checks the grant behind it once, as the README says.

With `--via mcp` it checks the first three through the MCP server, with the token of each demo person. It does not check `agg_kitchen_target_monthly`, silver or raw.

The plugin cannot sign a person in yet. Claude Code signs in to a server with OAuth, and Snowflake's MCP server does not let a client register itself. Two steps are missing, and neither has been tried:

1. The account owner creates an OAuth security integration for a public client. Its redirect address is `http://localhost:PORT/callback`, which Snowflake accepts only with `OAUTH_ALLOW_NON_TLS_REDIRECT_URI = TRUE`.
2. Each person gives Claude Code the client ID and the port of that integration. The documentation lets an MCP entry read an environment variable in its address but does not say so for the client ID, so the plugin leaves it out. A person can add the server under their own name with `claude mcp add --transport http --client-id ID --callback-port PORT NAME ADDRESS`. Claude Code then uses that entry in place of the plugin's, because both have the same address.

## Repository layout

| Decision | Chosen over | Why |
|---|---|---|
| The legacy is a repo of its own | a folder or a tag in the target repo | A reader sees the "before" with nothing of the "after" in it. Switching it off is archiving one repo. |
| The target is one repo | a repo per tool | A change to a metric touches the model, the knowledge base, a golden case and the generated view. In one repo that is one pull request. |

This repo when the migration runs:

```text
loctu-data-platform/
  dbt/                   models, macros, tests, contracts
    models/one_to_one/   step one, removed at cutover
  kb/                    knowledge base
  evals/                 golden cases
  snowflake/setup/       account setup scripts
  snowflake/semantic/    the generated semantic views
  plugin/                the analyst plugin
  ingestion/             generator, fetchers, load_raw.py
  supabase/migrations/   the schema of the source database, one file per change
  report/                the daily report
  airflow/dags/          DAGs
  airflow/plugins/       the plugin that sends the alerts
  airflow/Dockerfile     the image: Airflow, a second Python and the repo's code
  ops/compose/           the Airflow stack on one machine
  ops/maintenance/       disk check, dump of the Airflow database
  ops/deploy/            applies a commit on the machine and rolls back
  ops/test/              runs a branch on the test stack
  tools/                 checks, clients
    parity.py            compares the two sides
    migration_gate.py    closes a gate
    check_access.py      access expectations
    build_semantic.py    writes the semantic views from the KB
    apply_semantic.py    creates the semantic views on the warehouse
    check_semantic.py    compares the views with gold
    build_glossary.py    writes the glossary of the plugin from the KB
    build_manifest.py    writes the manifest of the KB: what each atom links, feeds and is tested by
    generated.py         writes or checks a file the KB generates
    clone_test.py        replaces the test databases with a clone of production
    latest_as_of.py      the last loaded day, for a build outside the nightly run
    drop_ci_schemas.py   drops the schemas CI built for a pull request
  .github/workflows/     CI/CD
  migration/             archived by the cutover pull request
    inventory.md         components by port; jobs by class and write-pattern audit
    parity.yml           what is compared with what
    export_history.py    the one-off history export
    results/ †           one file per gate, one file per day
    cutover.md           the runbook and the log
```

The legacy repo is simple on purpose: a metric formula is repeated wherever it is used, so that it shows the four pains. It holds one DAG, DDL and DML scripts in `airflow/dags/sql/`, a runner `airflow/scripts/run_sql.py` that caps the bytes billed by each query, the hand loader, the old report, the Cube model and the old release script. It must still run correctly and be rerunnable for an as-of day, because parity compares against it. It holds no secret and no real company name, because it is public.

## A schema change of the source

The schema of the source database is the files of `supabase/migrations/`, applied in file-name order. Nothing else creates or changes a table: the generator writes rows, and stops with the error of the database when a table is missing. The Supabase GitHub integration is connected since 2027-01-02, with the settings in [operations/supabase.md](operations/supabase.md). Its first deploy ran that day and applied the two baseline files. Steps 4 to 6 below have not run yet.

1. A pull request adds a file `<timestamp>_<name>.sql`, with a timestamp of 14 digits later than every file before it. The same pull request declares a new column in `dbt/models/bronze/_bronze__sources.yml`, and a test fails without it.
2. CI applies the whole folder twice to an empty Postgres and refuses a file that drops or renames a table or a column or changes a column type.
3. On the merge to `main`, the integration applies the new file, with its option "Deploy to production" on. Supabase records it in `supabase_migrations.schema_migrations`.
4. Fivetran brings the column to `RAW` once rows of the table change. A new column that is empty is synced only after another data change to the table.
5. In the nightly run `schema_notice` compares `RAW` with the declared columns. Staging ignores a column until it is declared and a staging model selects it.
6. Each day `source_schema`, the first task of `simulator_day`, compares the database with the files of the image: the columns and their types, row level security and the policies of the schemas `kitchen` and `story`. A difference fails the task, and its log has one line per difference.

A declared column that `RAW` lacks stops the nightly run at `schema_notice`. So after the merge, and before the deploy of that commit is approved, check that the column is in `RAW`. A table that seldom changes, such as `kitchen.kitchens`, needs a changed row first.

Between the merge of a migration and the deploy of that commit, the database is ahead of the image, so `source_schema` reports the new column as `in the database, in no migration` until the deploy. Run from a checkout of `main`, the same check answers for the files that were merged: `python tools/source_schema.py --as-of <day>`, with `PLATFORM_PG_DSN` set.

| Decision | Chosen over | Why |
|---|---|---|
| A migration only adds, and is safe to run twice | any statement | Fivetran, the loaders and the staging models read columns by name, and the one-time history tables in `RAW.KITCHEN_HISTORY` cannot follow a rename. |
| The integration applies a migration | the generator, or a person in the SQL editor | The change is reviewed first and has one owner. A change made in the SQL editor bypasses the history of applied migrations. |
| The first two files hold the schema as it was | a dump of the database | Both are safe on a database that already has the tables. |
| `source_schema` compares the live database with the files each day | trusting a deploy that reported success | `create table if not exists` looks at the name only. A table that was changed in the SQL editor keeps its own columns, the deploy succeeds, and no other check reads the live structure. |
| The check reads the migration files as text | a second database built from the files on the machine, or a snapshot file kept by hand | The machine has no spare Postgres, and a snapshot is one more file to keep true. A test on the Postgres of CI holds the reading: the structure read from the files is the one Postgres creates. |
| The check is a task of `simulator_day` and does not stop the generator | a step of the nightly run, or a job in CI | Only the simulators hold the address of the source database, and GitHub holds no secret for it. A failed check sends the task-failed message, and the rows of the day are still written. |

To fill an empty database before the integration is connected, run the files against it by hand in file-name order. The second one needs the role `anon`, which Supabase has.

## The image and the stack

One image runs production and the test stack, and one env file per stack tells them apart.

| Decision | Chosen over | Why |
|---|---|---|
| dbt and the tools have their own virtualenv, `/opt/pipeline` | installing them beside Airflow | Airflow pins several hundred packages, and dbt needs other versions of some of them. |
| dbt packages and the manifest are made when the image is built | `dbt deps` before each run | A run needs no package hub, and the tools that read the manifest find it before the first dbt step. |
| `LocalExecutor` | Celery with Redis and workers | One machine and one chain. The scheduler runs the tasks. |
| No triggerer | the official file, which starts one | No task is deferrable. |
| The pool `public_api` is set by `airflow-init` at every start | a click in the UI | A new metadata database has it too, and setting it twice changes nothing. |
| Landing, ledger and daily parity files are folders of the machine | named volumes | They are read and backed up without Docker, and they stay when the stack is removed. |
| The address of the source database is a key file, and only the commands of the simulators read it | a line in the env file | Every task gets the whole env file. A file keeps the address out of the environment of the other tasks. It is not a wall, because all tasks run as one user, so a test checks that no other command names it. This covers Postgres alone. The Google key file is one service account for every task: the generator opens the ops sheet with it for writing, and `fetch_sheets.py` asks for read-only scopes by its own choice. |
| `db_clean` and `metadata_dump` take the password of the metadata database from `AIRFLOW_DB_PASSWORD` | Airflow's own setting | Airflow replaces that setting inside a task, so a task cannot reach the database through it. |
| A failed maintenance step does not stop the next one | a chain that ends at the first failure | The five steps do not need each other, and a failed cleanup is the night on which the disk check matters most. |
| `orders_intraday` runs only the tests whose tables it builds or reads | every test that touches those tables, dbt's default | One of them compares the orders with `agg_kitchen_daily`, which has no row for today until the next night. It would fail at every load. |
| `orders_intraday` checks in production that the report is sent | `SHADOW` off as the sign that the cutover is over | The DAG is unpaused at the switch and paused at a rollback. `SHADOW` is also off before the first compared night, and stays on for seven days after the switch. |
| The five other DAGs stop a run after two hours | no limit | Each DAG has one run at a time. A step that hangs would hold that slot and nobody would be told. Two hours is shorter than the gap to the next run of each of them. |
| The dump goes to blob storage with `curl` | the Azure command line in the image | The image has `curl` and `pg_dump` already. |

`airflow-init` migrates the metadata database, makes the user `admin` and sets the pool. The other services wait for it. The UI listens on `127.0.0.1` only.

`maintenance` runs at 03:00. It removes Airflow's own history after 30 days, task logs after 5 days and landing snapshots after 30 days. The exported history in the landing folder stays. Then it dumps the metadata database and checks that the disk is not more than 80 percent full. The dump is `airflow-metadata/<day>.sql.gz` in the container of `BACKUP_CONTAINER`, and the day is the as-of of the run, so the dump of 03:00 on 2 December is `2026-12-01.sql.gz`, whenever it is made. A rerun replaces that file with the database as it is at the time of the rerun. The machine needs a system-assigned identity with the role Storage Blob Data Contributor on that container, and a lifecycle rule on the container deletes a dump after 30 days.

`refresh_test_clone` replaces `ANALYTICS_TEST` and `RAW_TEST` at 02:00. A clone keeps the grants on the schemas and tables inside it and loses those on the database itself. `PLATFORM_TRANSFORMER` makes both clones and owns them. The test stack signs in as `PLATFORM_SVC` with that role, and `load_raw` takes `PLATFORM_LOADER`, so the tool then grants that role `USAGE` on `RAW_TEST`. The loader owns the raw schemas and tables it writes, and Snowflake's page says that a clone keeps the privileges on them. It does not name ownership, so the first load into `RAW_TEST` has to show that the loader may write.

CI builds the image to check it. It publishes that image to the GitHub container registry, tagged with the commit, only when no round it waits for failed and while the repository variable `PUBLISH_IMAGE` is `true`, and that is not set yet. Until then, and for the first start, build the image on the machine, from a checkout without local edits:

```bash
docker build -f airflow/Dockerfile --build-arg PLATFORM_COMMIT="$(git rev-parse HEAD)" -t data-platform:"$(git rev-parse --short HEAD)" .
```

The name after `-t`, such as `data-platform:41adc20`, is the value of `AIRFLOW_IMAGE` in the env file. `PLATFORM_COMMIT` keeps the commit the image was built from, and each parity result file names it. Without it `tools/parity.py` asks git, and there is no checkout in the image, so the nightly `parity` step fails.

Before the first start, make the folders outside the checkout and give them to user 50000, the user of the image. The key files are `snowflake.p8`, `google.json` and, on production only, `platform_pg_dsn`, which holds the address of the source database on one line. The keys folder has mode 700 and each file 400, so only that user and root can read them. `install` copies the files, and when that has worked `rm` removes the originals. On a test stack, leave `platform_pg_dsn` out of both commands, because `install` fails on a missing file and the originals then stay:

```bash
sudo install -d -o 50000 -g 0 <landing folder> <ledger folder> <daily results folder>
sudo install -d -o 50000 -g 0 -m 700 <keys folder>
sudo install -o 50000 -g 0 -m 400 snowflake.p8 google.json platform_pg_dsn <keys folder> \
    && rm snowflake.p8 google.json platform_pg_dsn
cp ops/compose/.env.example ops/compose/.env
docker compose -f ops/compose/docker-compose.yml up -d
```

Fill every line of `.env` between the last two commands. Four may stay empty: `ENV_FILE_PATH` when the file is `ops/compose/.env`, `KITCHEN_SCHEMA` for `KITCHEN`, `SHADOW` when the legacy is not compared and `REPORT_MODE` before the cutover, for a report that is not sent. For a second stack, pass its own file with `--env-file` and `-p`, and set `ENV_FILE_PATH` in it to its full path. `AIRFLOW_DB_PASSWORD` stands in an address, so keep it to letters and digits.

`SHADOW=on` adds the step `parity`, which measures the layers whose gate file, `migration/results/<layer>.json`, has no open line. These files reach the container only inside the image, because the stack mounts `migration/results/daily` and nothing else of that folder. So commit a gate file first and build the image after it. A gate measured inside a container is lost with the container. While the image holds no closed gate, `parity` fails every night and `ping` does not run.

Put every value in the env file in single quotes. Compose replaces `$NAME` in a value without quotes or in double quotes, and puts nothing there when `NAME` is not set. The value in the container is then another one, and at most a warning says so. A single quote inside the value is written `\'`.

Airflow creates each DAG paused, so after `up -d` nothing runs at night. On the production stack, unpause `platform_daily` and `maintenance` when the first night may run:

```bash
docker compose -f ops/compose/docker-compose.yml exec airflow-scheduler airflow dags unpause platform_daily
docker compose -f ops/compose/docker-compose.yml exec airflow-scheduler airflow dags unpause maintenance
```

The other four stay paused until their moment. The same command unpauses each of them:

| DAG | Unpause it | Why not earlier |
|---|---|---|
| `simulator_day` | when the replay of past days has ended | It writes every day up to yesterday at once, and the replay writes them one by one. |
| `orders_intraday` and `simulator_intraday` | at the cutover, step 4 of the [runbook](../migration/cutover.md) | Until then the two sides are compared on complete days only. |
| `refresh_test_clone` | before the test stack is used for the first time, after a night of `platform_daily` has succeeded | Without a test stack nobody reads the clones, and before the first night there is nothing to clone. |

The test stack holds `platform_daily` and `orders_intraday` only.

The newest run that is already due starts as soon as a DAG is unpaused, for `platform_daily` the one of the last 00:30, and the next one starts on schedule. For `simulator_intraday`, unpaused in the morning, that is 19:45 of the day before. That day is complete, so the run fails with `sources hold data through ...` and one alert. Nothing has to be done, and the run of 10:45 works. `No paused DAGs were found` means that the DAG is already unpaused or that the DAG processor has not read the file yet. A DAG stays unpaused when the stack is started again, because the metadata database remembers it.

## Deploy

`.github/workflows/deploy.yml` starts on a push to `staging` or `main`. Its first job, `settings`, looks which secrets the repository holds. While one is missing, it names it in the summary of the run and every other job is skipped. No deploy has run yet.

| Push to | What runs |
|---|---|
| `staging` | `dbt build --target staging` for the last loaded day as `PLATFORM_CI_SVC`, then `tools/check_access.py --via sql --target staging` |
| `main` | After the approval of the environment `production`: a look whether the registry holds the image of the commit, `ops/deploy/apply.sh <commit>` on the machine, and then the dbt docs on GitHub Pages |

On `staging` the access check fails until the owner decides on a grant, because it takes the three persona roles and `PLATFORM_CI_SVC` holds none of them.

GitHub signs in to Azure with OIDC, so it stores no cloud key, and the script travels through Run Command, so the machine opens no port. The job passes only when the answer of the machine holds the line `DEPLOYED <commit>`. The job log is public, so it shows only the lines that start with `DEPLOY`. Everything else `apply.sh` prints is in `ops/deploy/logs/<commit>.log` in the checkout on the machine, and a second deploy of the same commit replaces that file. The price is that the cause of a failed deploy is read on the machine, as described in [A deploy failed](alerts.md#a-deploy-failed).

| Step of `apply.sh` | What it does |
|---|---|
| 1 | `active_runs.sh` lists the queued and running DAG runs. If there is one, the script prints it with `DEPLOY FAILED: a DAG run is active` and changes nothing. It also stops with `DEPLOY FAILED: <reason>` when the database does not answer. |
| 2 | Remembers the commit of the checkout and the line `AIRFLOW_IMAGE` of `ops/compose/.env`, and stops in the same way when that line is not there. |
| 3 | Moves the checkout forward to the commit. A commit that is not ahead of the checkout fails here, so an old deploy that is run again does not bring old code back. |
| 4 | Writes the new image into `.env`, pulls it and waits until every service is healthy. |
| 5 | Reads the DAG files into the metadata database and fails on an import error. Without the first part the list could still be the one of the old image. |
| 6 | In the scheduler: `dbt build --target prod` for the last loaded day, `tools/apply_semantic.py`, which creates the semantic views from their files, `tools/check_semantic.py` and `tools/check_access.py --via sql --target prod`. |
| 7 | When one of the steps 3 to 6 fails: goes back to the remembered commit and image and starts the stack. After a failure in step 6, the only step that changes the view, it also creates the view from the file of the old image. Then it prints `DEPLOY FAILED at step N; rolled back to <commit>`. |

A rollback restores the commit, the image and the semantic views. A view that only the failed commit added stays in place. It does not restore the gold tables: what the failed commit built stays until the next build.

What the deploy and its rollback leave to a person:

- An old view that does not fit the new tables. When the failed commit renamed or dropped a column the old view reads, the view cannot be created and the message says that the rollback failed too. Build gold again from the old image and run `tools/apply_semantic.py`.
- The metadata database. An image with a newer Airflow migrates it, and the old image may not start on it. Restore the dump of the night in that case.
- A DAG run that starts after step 1. The script looks once. Do not approve a deploy shortly before a scheduled run.
- The first start. The stack must be running, because step 1 asks its database.

A run that stays queued in a paused DAG also stops a deploy. The log on the machine names it.

The docs are built with a made-up value for `DBT_HASH_SALT`. The compiled SQL on the public page shows the salt, so the one of production must never reach that job. The page holds `manifest.json`, which the CI job `dbt_ci` compares a pull request with.

| Setting of the repository | Kind | Used for |
|---|---|---|
| `SNOWFLAKE_ACCOUNT`, `SNOWFLAKE_PRIVATE_KEY` | secret | `PLATFORM_CI_SVC` in CI, on `staging` and for the docs |
| `STAGING_HASH_SALT` | secret | the salt of `ANALYTICS_STAGING`, another one than in production |
| `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID` | secret | the OIDC sign-in |
| `VM_RESOURCE_GROUP`, `VM_NAME` | secret | the machine |
| `PLATFORM_USER`, `PLATFORM_CHECKOUT` | secret | the user that owns the checkout and may use Docker, and the full path of the checkout |
| `PUBLISH_IMAGE` | variable | `true` lets CI push the images |

The names of the cloud and the machine are secrets, because the job log of a public repository is public and GitHub masks a secret in it, not a variable. The price is that the settings page does not show their values again.

The environment `production` needs its reviewer before the last of these is set. GitHub creates an environment that does not exist, without a reviewer, and the next merge would then deploy at once. The machine pulls the image without a sign-in, so the package has to be public.

## Test stack

One command, on the machine and from the checkout, runs the nightly chain of a branch beside production:

```bash
IMAGE_REPOSITORY=ghcr.io/<owner>/<repository> bash ops/test/run.sh <branch>
```

It takes the last commit of the branch, checks it out in a second folder, `<checkout>-test`, and starts the Compose project `airflow-test` with the image of that commit. Then it triggers `platform_daily` for the last loaded day, waits, prints `TEST RUN <state> for <as_of> on <commit>` and removes the stack with its metadata database. With `--keep` after the branch the stack stays, and this removes it:

```bash
docker compose -p airflow-test down --volumes
```

Before the first run, copy `ops/compose/test.env.example` to `ops/compose/test.env` and fill it like `.env`. Give the test stack folders of its own for landing, ledger and daily results, and the salt of production, because the clone holds keys made with it. The script sets the environment, the two test databases, `SHADOW` and `REPORT_MODE` itself, so a wrong line in `test.env` cannot point the run at production or send a report. The file has no line for an alert, a mail server, Fivetran or the backup, because nothing in the test chain uses them.

- The image has to be in the registry. A pull request that changes only a model, the knowledge base or a loader builds none. Start the workflow `ci` by hand on the branch: that run builds it, and publishes it when every round before it passes.
- The clone has to be there, and it is replaced at 02:00. A test run that is active at that moment loses its tables.
- Nothing has run on this stack yet.

## Migration inventory

Each part of the legacy stack, with its port and its replacement, is listed in [migration/inventory.md](../migration/inventory.md).

Each legacy job, with its class and its write pattern, is listed in the same file.

## Migration method

The history export and load, the parity configuration, the one-to-one models, `tools/parity.py` and `tools/migration_gate.py` are built, and none has run on a warehouse. The rest of the migration tooling in this section is not, and no gate has been measured.

### One change per comparison

Each gate compares two things that differ in one way, so a wrong number has one place to look.

| Gate | What is new | What stays the same | Compared with |
|---|---|---|---|
| Raw | the loaders | the sources, the as-of date | legacy bronze |
| One-to-one | the engine, and dbt as the tool that runs the SQL | the logic, the grain, the write window | the legacy table for the same as-of |
| Layered | the shape, with contracts and tests | the engine, the input | the output of the one-to-one model |
| Serving | the reader | gold | the numbers of the legacy report and the net revenue formula of its Cube file |

A one-to-one model changes only the dialect. A mistake in the legacy logic is copied and listed in [migration/inventory.md](../migration/inventory.md), because a fix made during the move would hide a mistake of the move. In step two the layered model changes the rule or keeps it, and the same table says which. These models read raw and may hold warehouse SQL. Raw is append-only, so they keep the last loaded row of each key through the macro `dedupe`, and they read a kitchen table through `kitchen_rows`, which stacks the history and Fivetran's table. For that reason their folder is exempt from R1 and R2 until it is removed.

### Parity configuration

One file, `migration/parity.yml`, says what is compared with what: the layer, the legacy table, the target model, the key, each compared column with its measure (`sum`, `distinct`, or `count_true` for a boolean), the day column, the further columns to split by and every known difference with its reason. A serving row compares one number: it holds its name, its reader and one statement per side instead of tables and columns. One tool reads it, so a skipped column is a reviewed line and not a hidden exception in code.

In the one-to-one and layered layers a table is compared day by day, and `fct_orders` and `agg_kitchen_daily` also kitchen by kitchen. One total per table was rejected, because an amount on the wrong day or in the wrong kitchen leaves the total unchanged. `dim_account` has no day and stays one total. A day that only one side holds is an open line.

Counts must be equal. Two sums are equal when they differ by less than 0.0001, or by one part in 10^12 for a very large sum. That covers the noise of adding floats in another order. A tolerance in percent was rejected, because half a percent of seven months of orders is about a whole day.

The comparison does not look at rows. Two orders of one kitchen on one day can trade values and it sees nothing, and so can two accounts in `dim_account`. The raw layer counts keys only.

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

A gate is closed only when `tools/migration_gate.py` has written its result file with zero open lines. An open line is a compared measure that differs and has no known difference in the configuration, or a day that only one side holds. A sentence in a report was rejected as proof, because it cannot be rerun.

| Gate | Result file | Must hold |
|---|---|---|
| Raw | `migration/results/raw.json` † | the distinct keys of each source table are equal |
| One-to-one | `migration/results/one_to_one.json` † | counts and sums equal, per day and legacy table |
| Layered | `migration/results/layered.json` † | counts and sums equal, per day and final model that has a legacy table |
| Serving | `migration/results/serving.json` † | each metric that both sides serve is equal |

Each file records the as-of date, the commit, the time and both values of every line. A one-to-one or layered table has one line for its rows, one for its number of slices, which are its days or its days and kitchens, and one for each measure that differs in a slice. For these two layers the file also holds the latest day of each side, `data_through`. When that is not the as-of, the tool stops with code 2 and writes nothing. Revenue against target has no legacy side, so the serving gate names it as target only and golden cases K14 and K15 prove it. The tool does not measure a gate while any gate below it is missing or has open lines. A change to a model or to the configuration runs its gate again, and the gates above it.

When a table differs, the legacy SQL is first rerun at the same as-of into a scratch dataset. If the rerun and the stored table differ, the rerun is the reference and the finding is logged. What is left between the reference and the target becomes either a fix or a known difference with its reason.

### Daily parallel run

Both pipelines build every day, and every report and dashboard stays on the legacy. The exit is 14 consecutive clean days, each a daily file that holds the raw, one-to-one and layered layers with zero open lines. A serving entry must be clean too when the file has one. A day without one of the three layers ends the count, like a missing day. A failed day restarts the count after the fix. A day is measured only while the tables of both sides end on it, so one state cannot be counted as two days. Real days are used because a replay cannot show a late feed, a slow night or a broken schedule. A demonstration replays 14 past as-of dates in order, on tables that hold no later day, and measures each before the next is built.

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
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/functions/concat: CONCAT takes one or more expressions and returns NULL when any of them is NULL.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/identifiers-syntax: an unquoted identifier may start with an underscore and is stored in upper case. A double quote inside a quoted identifier is written as two double quotes, and the page names no other escape.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/data-types-text: a backslash escapes a single quote in a single-quoted text, and a dollar-quoted text stands between two pairs of dollar signs.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/constructs/at-before: AT and BEFORE after a table name read its data as it was at a time, an offset or a statement.
- 2026-12-28, https://docs.snowflake.com/en/user-guide/cleanrooms/troubleshooting: the messages "Object '...' does not exist or not authorized" and "SQL access control error: Insufficient privileges to operate on table".
- 2026-12-28, https://docs.cloud.google.com/bigquery/docs/reference/standard-sql/string_functions: CONCAT takes one or more values and returns NULL when any of them is NULL.
- 2026-12-28, https://docs.cloud.google.com/bigquery/docs/schemas: a column name may start with an underscore, and the reserved prefixes do not include `_rows` or `_keys`.
- 2026-12-28, https://docs.getdbt.com/docs/local/connect-data-platform/snowflake-setup: the account, user, role, database, warehouse and schema fields of a profile, and key-pair sign-in by path or by value.
- 2026-12-28, the installed dbt-snowflake 1.12.6 source, `dbt/adapters/snowflake/connections.py` and `dbt/include/snowflake/macros/materializations/incremental/merge.sql`: the field for a key file is private_key_path, an empty path means no key, a profile without a user is refused, and the delete and the insert of `delete+insert` run in one transaction.
- 2026-12-28, https://docs.getdbt.com/reference/resource-configs/snowflake-merge-behavior: the Snowflake adapter supports merge, append, delete+insert, insert_overwrite and microbatch, and a merge fails when the unique key is not unique.
- 2026-12-28, https://docs.getdbt.com/docs/build/incremental-strategy: delete+insert deletes the rows of the unique key and inserts the new ones, and suits a key that is not unique per row; merge overwrites the matched rows.
- 2026-12-28, https://docs.getdbt.com/reference/resource-properties/freshness: warn_after and error_after can be set alone, a source with neither is not checked, and `freshness: null` under the config of a table turns the check of its source off for that table.
- 2026-12-28, https://docs.getdbt.com/docs/build/sources: the same table-level `config: freshness: null` in a full example. The installed dbt-core 1.10.23, `dbt/parser/sources.py`, reads it from the config of the table.
- 2026-12-28, https://dbt-labs.github.io/dbt-project-evaluator/1.4/customization/excluding-packages-and-paths/: exclude_paths_from_project takes regular expressions that are matched with the path of a model.
- 2026-12-28, https://fivetran.com/docs/core-concepts/system-columns-and-tables: _fivetran_synced is the time of the last sync of a row, and _fivetran_deleted is a boolean that marks a row deleted in the source.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/functions/convert_timezone: the two-argument form takes the source time zone from a TIMESTAMP_TZ value and returns TIMESTAMP_TZ in the target time zone.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/functions/to_date: the date portion of a timestamp is extracted.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/functions/datediff: second ignores the fractional seconds, and microsecond uses the first six digits of them.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/functions/trunc: truncation is towards zero.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/functions/dateadd: adding days to a date returns a date.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/functions/array_generate_range: the stop value is left out, and the array is empty when start is not below stop.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/functions/flatten: a row that cannot be expanded is left out unless OUTER is true.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/constructs/join-lateral: a lateral join may use INNER JOIN, and a lateral table function takes no ON clause.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/functions/count_if: it returns NULL when no record meets the condition.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/functions/iff: a condition that is NULL gives the second value.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/functions/sum: NULL records are skipped, and the sum is NULL when all are NULL.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/functions/grouping: 0 for a row grouped on the expression, 1 for a row that is not.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/constructs/group-by-cube: up to seven elements, and an element may be a column alias of the select list.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/functions/round: halves round away from zero by default, and a FLOAT gives a FLOAT that may not round as expected.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/functions/lag: the default outside the window is NULL.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/functions/max: MAX as a window function takes a window frame.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/functions-window-syntax: ROWS BETWEEN UNBOUNDED PRECEDING AND n PRECEDING is allowed.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/constructs/qualify: QUALIFY filters on a window function after it is computed.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/constructs/order-by: with the default setting NULL values come last in ascending and first in descending order.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/sql/select: an alias that equals the name of another column in the query is advised against.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/data-types-numeric: NUMERIC without precision and scale is NUMBER(38,0).
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/operators-arithmetic: a division of two numbers keeps at most 12 decimals, or the scale of the numerator when that is larger, and rounds the rest.
- 2026-12-28, https://docs.cloud.google.com/bigquery/docs/reference/standard-sql/timestamp_functions: TIMESTAMP_DIFF counts whole intervals and truncates towards zero.
- 2026-12-28, https://docs.cloud.google.com/bigquery/docs/reference/standard-sql/mathematical_functions: ROUND rounds halves away from zero.
- 2026-12-28, https://docs.cloud.google.com/bigquery/docs/reference/standard-sql/operators: dividing two INT64 values gives a FLOAT64.
- 2026-12-28, https://docs.cloud.google.com/bigquery/docs/reference/standard-sql/aggregate_functions: COUNTIF gives the number of TRUE values.
- 2026-12-28, https://docs.getdbt.com/reference/dbt-jinja-functions/dispatch: dispatch looks for the macro of the adapter first and then for the default one. The project's macros do not use it, because dbt looks up every dispatched macro while it parses, and the structure round parses on DuckDB.
- 2026-12-28, https://docs.getdbt.com/reference/dbt-jinja-functions/env_var: it works wherever dbt renders Jinja, and the second argument is used when the variable is not set.
- 2026-12-28, https://docs.getdbt.com/reference/dbt-jinja-functions/exceptions: raise_compiler_error stops the model with the given message, and the page advises to call it only when execute is true.
- 2026-12-28, https://docs.getdbt.com/reference/dbt-jinja-functions/target: target.name is the name of the active target, and `--target` changes it for one command.
- 2026-12-28, https://docs.getdbt.com/reference/dbt-jinja-functions/execute: it is false while dbt parses and true when it compiles or runs.
- 2026-12-28, https://docs.getdbt.com/docs/build/project-variables: Jinja in the vars of the project file is taken literally, so the salt is read in the macro.
- 2026-12-28, https://docs.getdbt.com/best-practices/writing-custom-generic-tests: a generic test is a test block that takes model and column_name, returns the failing rows, and may live in the macros folder.
- 2026-12-28, https://docs.getdbt.com/reference/resource-properties/unit-tests: an input is a ref or a source call, every ref and source of the model is listed, overrides can set macros, vars and env_vars, and the file lives under the model paths.
- 2026-12-28, https://docs.getdbt.com/docs/build/unit-tests: a row names only the columns the test needs, and the direct parents of the model must exist in the warehouse.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/functions/sha2: the digest is 256 bits by default and is returned as a hex string. The page does not say what a NULL gives.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/constructs/with: a recursive CTE needs a column list and UNION ALL.
- 2026-12-28, https://docs.snowflake.com/en/user-guide/queries-cte: the recursion runs until a step returns no row, and the page names no limit on the steps.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/date-time-examples: a date plus 1 is the next day.
- 2026-12-28, https://docs.sqlfluff.com/en/stable/configuration/templating/jinja.html: a macro can be defined in the configuration, and it wins over a macro of the same name loaded from a path.
- 2026-12-28, the same page: library_path points to a folder of Python modules, and a template calls a function through the name of its module.
- 2026-12-28, https://docs.getdbt.com/reference/dbt-jinja-functions/cross-database-macros: the arguments of dateadd, datediff, date_trunc and last_day, and last_day supports month and quarter.
- 2026-12-28, https://docs.getdbt.com/reference/resource-configs/contract: a numeric type without a scale may keep whole numbers only, dbt does not compare precision and scale, and an incremental model with a contract needs append_new_columns or fail.
- 2026-12-28, https://docs.getdbt.com/docs/build/incremental-models: is_incremental is true when the table exists, the model is incremental and there is no full refresh; a matching unique key updates the row; a column added by append_new_columns stays empty in old rows; `--full-refresh --select my_incremental_model+` rebuilds the model and everything after it, the incremental ones too.
- 2026-12-28, https://docs.getdbt.com/reference/resource-properties/unit-test-overrides: a unit test of an incremental model sets is_incremental. The page says that an override reaches only what the model reads directly. The installed dbt-core 1.10.23 also carries an overridden var into a macro the model calls, seen in the compiled SQL of the unit tests.
- 2026-12-28, https://docs.snowflake.com/en/user-guide/tables-auto-reclustering: a clustering key is all that automatic clustering needs, and it is billed.
- 2026-12-28, https://docs.snowflake.com/en/user-guide/tables-clustering-micropartitions: the value range of every column is kept per micro-partition and is used to skip partitions, and a predicate that holds a subquery is not used for it.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/functions/year: DAYOFWEEKISO is 1 for Monday to 7 for Sunday whatever WEEK_START is, and DAYOFWEEK follows that parameter.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/functions/date_trunc: a date gives a date.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/functions/least: it takes dates, and it is NULL when any argument is NULL.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/functions/is-distinct-from: two NULL values are not distinct, and a NULL and a value are.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/functions/avg: NULL records are left out, and the result is NULL when all are NULL.
- 2026-12-28, https://docs.getdbt.com/docs/build/incremental-strategy: incremental_predicates is a list of SQL conditions that go into the `on` of the merge, DBT_INTERNAL_DEST is the alias of the target table, and dbt does not check their syntax. The installed dbt-core 1.10.23 renders the list when it parses, with the `--vars` of the command.
- 2026-12-28, https://docs.getdbt.com/docs/build/unit-tests: an incremental model has to exist in the database before its unit tests run, and `dbt run --empty` builds an empty version of it.
- 2026-12-28, https://docs.getdbt.com/reference/resource-properties/data-formats: an input in the sql format is a query. The installed dbt-core 1.10.23 does not look up the columns of the table for such an input, so the unit tests of the savings, kitchen and market models give `this` as a query and run before their model exists. The page asks for all columns in this format. One column is enough here, because none of these models reads `this`.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/functions/dateadd: the part comes first, a negative value subtracts, a month that lacks the day gives its last day, and a date plus days or months is a date.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/functions/last_day: without a part it is the last day of the month, and it returns a date.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/functions/date_trunc: the part comes before the date, and truncating to a week follows the WEEK_START parameter. The golden cases find a Sunday with DAYOFWEEKISO, which does not.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/functions/year: DAY is the day of the month, from 1 to 31.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/functions/nullif: NULL when both expressions are equal, else the first one. A rate divides by `nullif(..., 0)`, so an empty period gives NULL.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/functions/case: NULL when no condition is true and there is no ELSE, and a NULL condition is not true.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/functions/count: a NULL is not counted, with DISTINCT too.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/constructs/from: the alias of a subquery in FROM is optional.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/session-variables: SET gives a variable its value, and a query reads it as `$name` wherever a constant may stand. The queries of the knowledge base take their dates this way.
- 2026-12-28, https://docs.cloud.google.com/bigquery/docs/reference/standard-sql/functions-all: the list that holds the nine functions added to port rule R1.
- 2026-12-28, https://docs.getdbt.com/reference/dbt-jinja-functions/run_started_at: the time the dbt run started, in UTC by default.
- 2026-12-28, https://pypi.org/project/anthropic/: version 2.25.0 is the current release and needs Python 3.10 or later.
- 2026-12-28, https://platform.claude.com/docs/en/cli-sdks-libraries/sdks/python: `Anthropic()` reads ANTHROPIC_API_KEY, `messages.create` takes model, max_tokens and messages, the text is in the content blocks of type text, `usage` holds input_tokens and output_tokens, and a failed request is retried twice by default.
- 2026-12-28, https://platform.claude.com/docs/en/build-with-claude/structured-outputs/raw-json-schema: a JSON schema goes in `output_config.format` with type json_schema, and the text block of the reply holds the JSON.
- 2026-12-28, https://platform.claude.com/docs/en/build-with-claude/handling-stop-reasons: end_turn marks a reply the model completed; max_tokens, refusal and schema_enforcement_failed mark one that is not usable as it is.
- 2026-12-28, https://platform.claude.com/docs/en/build-with-claude/prompt-caching: `cache_control` of type ephemeral on a content block caches the prompt up to and including that block, for five minutes after its last use; a prefix below the minimum of the model is processed without caching and without an error; all input is input_tokens plus cache_creation_input_tokens plus cache_read_input_tokens.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/operators-flow: `->>` chains any SQL statements, and a client treats the chain as one statement.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/sql/call-with: a statement that starts with WITH can define a procedure and call it.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/parameters: STATEMENT_TIMEOUT_IN_SECONDS can be set on a session and on a warehouse, the lower value holds, and it counts queue and compile time.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/sql/alter-session: ALTER SESSION SET changes a parameter for the current session.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/sql/use-warehouse: USE WAREHOUSE sets the warehouse of the session.
- 2026-12-28, https://docs.snowflake.com/en/user-guide/snowflake-cortex/aisql: the AI functions are called without a schema, with names that start with AI_.
- 2026-12-28, the installed sqlfluff 4.5.0 source, `sqlfluff/core/linter/linter.py` and `sqlfluff/core/config/fluffconfig.py`: Linter.parse_string returns the tree and the violations, and the raw templater leaves braces in the text alone.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/functions-context: the functions that return the current date or time are CURRENT_DATE, CURRENT_TIME, CURRENT_TIMESTAMP, GETDATE, LOCALTIME, LOCALTIMESTAMP, SYSDATE and SYSTIMESTAMP.
- 2026-12-28, https://docs.snowflake.com/en/user-guide/security-column-intro: a masking policy is set on a column of a table or a view and holds wherever the column is used, the policy of the table runs before that of a view over it, and the owner of the object is masked too.
- 2026-12-28, https://docs.snowflake.com/en/user-guide/security-row-intro: a row access policy filters SELECT and the rows an UPDATE, DELETE or MERGE picks, and its expression runs with the role of the policy owner, so the reader needs no grant on the mapping table.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/sql/create-masking-policy: CREATE OR ALTER changes the body of a policy that is in use, and masking needs Enterprise Edition.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/sql/create-row-access-policy: the same for a row access policy, which returns a boolean.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/sql/alter-table: a table has one row access policy at most, and adding a second one fails.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/sql/alter-table-column: FORCE replaces the masking policy of a column in one statement.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/sql/alter-view: a view takes both policies with ALTER VIEW.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/sql/create-table: a replaced table loses its grants unless COPY GRANTS is given.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/functions/policy_references: it lists the objects a policy is attached to, given the name of the policy.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/sql/grant-privilege: a future grant on a schema makes the future grants on its database void for that object type, for every role. That is why no future grant on tables is in the scripts of this section.
- 2026-12-28, https://docs.snowflake.com/en/user-guide/security-access-control-privileges: APPLY lets a role attach a policy, and SELECT is the privilege to read a semantic view.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/parameters: ROWS_PER_RESULTSET limits the rows of an answer, and the page names the SQL API as its client.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/sql/create-user: TYPE = PERSON, and session parameters such as the statement timeout can be set on a user.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/functions/query_history: a user sees their own statements, and those of others with MONITOR or OPERATE on the warehouse.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/account-usage: the account-wide history opens with imported privileges on the SNOWFLAKE database, which equal every database role in it, or with the database role GOVERNANCE_VIEWER.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/sql/create-mcp-server: the specification lists the tools, there is no ALTER, and CREATE OR REPLACE drops the grants.
- 2026-12-28, https://docs.snowflake.com/en/user-guide/snowflake-cortex/cortex-agents-mcp: the types of tools, the settings read_only, query_timeout and warehouse of the SQL tool, the database role it needs, the address of a server, and the default role as the role of the session. The page does not give the argument or the answer of the SQL tool.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/snowflake-db-roles: CORTEX_USER, CORE_VIEWER and MONITORING_VIEWER are among the roles PUBLIC holds by default, CORTEX_AGENT_USER opens the agents and not the AI functions, and the view QUERY_HISTORY of ACCOUNT_USAGE belongs to GOVERNANCE_VIEWER alone.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/sql/revoke-database-role: the form that takes a database role from an account role.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/sql/grant-database-role: the form that grants one to an account role.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/sql/create-semantic-view: the order of the clauses, synonyms and comments, and EXECUTE AS CALLER, which is a preview.
- 2026-12-28, https://docs.snowflake.com/en/user-guide/views-semantic/sql: a logical table, its primary key, and a metric as an aggregate over one logical table.
- 2026-12-28, https://docs.snowflake.com/en/user-guide/views-semantic/inline-view: a logical table can be a query, and it then needs an alias.
- 2026-12-28, https://docs.snowflake.com/en/user-guide/views-semantic/callers-rights: with the rights of the caller the reader needs the grants on the tables too; with the rights of the owner SELECT on the view is enough. The policies hold in both.
- 2026-12-28, https://docs.snowflake.com/en/user-guide/views-semantic/querying: a query on the view wraps a metric in AGG and filters on a dimension.
- 2026-12-28, https://docs.snowflake.com/en/user-guide/views-semantic/validation-rules: the rules on keys, relationships and names.
- 2026-12-28, https://docs.snowflake.com/en/user-guide/programmatic-access-tokens: a token can be tied to one role, and a person needs a network policy to sign in with one.
- 2026-12-28, https://docs.snowflake.com/en/user-guide/snowflake-cortex/governance-and-availability/model-access-control: a role reaches a model through an application role or through CORTEX_MODELS_ALLOWLIST, and both cover the model that runs an agent. Every role holds CORTEX-MODEL-ROLE-ALL by default, and only the procedure in SNOWFLAKE.LOCAL revokes it. The allowlist is deprecated, can only be changed to 'None', and will be removed.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/sql/show-cortex-base-models: it lists the models available to the current role.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/sql/show-grants: the forms for a role and for an application role, and the columns privilege, granted_on and name. In its examples a grant on a database is USAGE on DATABASE, and a database role held by PUBLIC is USAGE on DATABASE_ROLE with the bare name of the role. No example shows the SNOWFLAKE database.
- 2026-12-28, https://docs.snowflake.com/en/user-guide/data-share-consumers: imported privileges are granted on a database that comes from a share, and SHOW GRANTS shows the roles that hold them as roles with USAGE on it.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/sql/show-parameters: the current value of an account parameter, without a running warehouse.
- 2026-12-28, https://docs.snowflake.com/en/user-guide/budgets/per-user-quotas: a credit limit per user and day, week or month, for Cortex Agents among others. Usage is counted within minutes and not in real time.
- 2026-12-28, https://docs.snowflake.com/en/user-guide/budgets/per-user-quotas-create: a limit is a whole number of credits from 1.
- 2026-12-28, https://docs.snowflake.com/en/user-guide/budgets/per-user-quotas-enforcement: a user who reaches the limit is refused new AI requests until the cycle ends.
- 2026-12-28, https://docs.snowflake.com/en/user-guide/snowflake-cortex/cortex-agents-resource-budgets: a budget follows the tag of an agent object, and enforcement can take up to eight hours.
- 2026-12-28, https://docs.snowflake.com/en/user-guide/snowflake-cortex/aisql-privileges-and-access: an AI function needs USE AI FUNCTIONS and CORTEX_USER or AI_FUNCTIONS_USER, and AI_AGG and AI_SUMMARIZE_AGG work with the privilege alone.
- 2026-12-28, https://docs.getdbt.com/reference/project-configs/on-run-start-on-run-end: a hook at the end runs after build, compile, docs generate, run, seed, snapshot and test. The installed dbt-core 1.10.23 also runs it when a model failed, and by default after source freshness too. `dbt/dbt_project.yml` turns that last one off, so the policies are applied once per run, at the end of the build.
- 2026-12-28, the installed dbt-snowflake 1.12.6 source, `dbt/include/snowflake/macros`: a table and a view are built with create or replace, an incremental model keeps its table, and copy_grants is off by default.
- 2026-12-28, https://docs.snowflake.com/en/user-guide/snowflake-cortex/cortex-agents-mcp, read again for the plugin: the address is https://<account_url>/api/v2/databases/{database}/schemas/{schema}/mcp-servers/{name}, with the organization and account name and a hyphen in place of each underscore. The server signs people in with OAuth and does not support dynamic client registration, and a session takes the default role of the person.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/sql/create-security-integration-oauth-snowflake: a public or a confidential client, and a redirect address without TLS only when OAUTH_ALLOW_NON_TLS_REDIRECT_URI is TRUE.
- 2026-12-28, https://docs.snowflake.com/en/user-guide/admin-account-identifier: the address of an account is orgname-account_name.snowflakecomputing.com, and the form with hyphens in place of underscores is accepted.
- 2026-12-28, https://docs.snowflake.com/en/user-guide/views-semantic/querying: a semantic view stands in the FROM clause, a metric goes inside AGG, and a dimension in the select list is also in GROUP BY. HAVING takes a metric inside AGG. The page keeps a row of the metric's table that has no match, and does not say what happens to a calendar day without orders.
- 2026-12-28, https://code.claude.com/docs/en/plugins-reference.md: the manifest is .claude-plugin/plugin.json and every other file is at the root of the plugin, skills in skills/ and the servers in .mcp.json. Only name is required.
- 2026-12-28, https://code.claude.com/docs/en/plugin-marketplaces.md and https://code.claude.com/docs/en/plugins/marketplace-reference.md: .claude-plugin/marketplace.json with name, owner and plugins, a source relative to the folder that holds .claude-plugin, and an entry with the same name as the manifest.
- 2026-12-28, https://code.claude.com/docs/en/plugins/loading.md: a version in the manifest keeps people on the copy they have until it changes, and without one the commit is the version.
- 2026-12-28, https://code.claude.com/docs/en/plugins/host-marketplace.md: either raise the version on each release, or leave it out and people follow the commits.
- 2026-12-28, https://code.claude.com/docs/en/mcp.md: a remote entry has type http and a url, `${NAME}` is replaced in the url and the headers, and some credential variables read as empty. The page lists only examples of those. A server that does not register clients needs a client ID, and a person's own entry wins over a plugin's with the same address.
- 2026-12-28, https://code.claude.com/docs/en/skills.md: the name and description of a skill, and `${CLAUDE_PLUGIN_ROOT}` in its text for a file of the plugin.
- 2026-12-28, https://query1.finance.yahoo.com/v8/finance/chart/{symbol}: the endpoint has no documentation page; the period1, period2 and interval parameters and the timestamp, close and exchangeTimezoneName fields of the answer are taken from one call for BZ=F and one for GC=F, and a client that sends the default name of the requests library gets 429.
- 2026-12-28, https://docs.slack.dev/messaging/sending-messages-using-incoming-webhooks/: a card is a POST of JSON with a text field and the content type application/json, an error answers with a status such as 400, 403 or 404, and the address holds a secret.
- 2026-12-28, https://docs.cloud.google.com/bigquery/docs/reference/standard-sql/date_functions: DATE_SUB takes a date and an INTERVAL of days, and DATE_TRUNC takes the date first and then MONTH, and gives the first day of the month.
- 2026-12-28, https://docs.snowflake.com/en/user-guide/views-semantic/querying: a select from a semantic view wraps a metric in AGG, a name may carry its logical table, and WHERE takes conditions on dimensions and facts only.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/functions/dateadd: DATEADD takes the part, the number and the date, and a day added to a date gives a date.
- 2026-12-28, the installed fsspec 2026.9.0 and gcsfs 2026.10.2 source, `fsspec/implementations/local.py` and `gcsfs/core.py`: mode x opens a new file and refuses one that exists, and gcsfs calls its support experimental.
- 2026-12-28, https://airflow.apache.org/docs/apache-airflow/3.3.0/authoring-and-scheduling/timetable.html: version 3.3.0, CronTriggerTimetable is imported from airflow.timetables.trigger and takes the cron string and a timezone.
- 2026-12-28, https://airflow.apache.org/docs/apache-airflow/3.3.0/core-concepts/dags.html: version 3.3.0, only a DAG object at the top level of a file is loaded, a file is read only when it holds the words airflow and dag, and the trigger rule all_done_min_one_success starts a task when every upstream task is done and at least one succeeded.
- 2026-12-28, https://airflow.apache.org/docs/task-sdk/1.3.0/api.html: the Task SDK of Airflow 3.3, DAG is imported from airflow.sdk, an operator takes retries, pool, trigger_rule and do_xcom_push, and retry_exponential_backoff is a multiplier where 0 turns it off and 2.0 doubles the delay with each retry.
- 2026-12-28, https://airflow.apache.org/docs/apache-airflow-providers-standard/stable/_api/airflow/providers/standard/operators/bash/index.html: BashOperator renders bash_command as a template, inherits the environment when env is not set, and fails on any exit code except 0 and 99, which skips the task.
- 2026-12-28, https://airflow.apache.org/docs/apache-airflow/3.3.0/cli-and-env-variables-ref.html: version 3.3.0, the arguments of airflow tasks clear, tasks states-for-dag-run, dags list-runs, jobs check and backfill create, whose from and to dates are both inclusive.
- 2026-12-28, https://airflow.apache.org/docs/apache-airflow/3.3.0/core-concepts/backfill.html: version 3.3.0, a backfill has its own limit of active runs beside the one of the DAG, and the reprocess behavior completed runs a date again when its run failed or succeeded.
- 2026-12-28, the source of Airflow at tag 3.3.0, `airflow-core/src/airflow/ti_deps/deps/trigger_rule_dep.py`: under all_done_min_one_success a failed and a not started upstream task both count as done, and without one success the task is marked upstream_failed.
- 2026-12-28, https://airflow.apache.org/docs/apache-airflow/3.3.0/administration-and-deployment/listeners.html: version 3.3.0, the hooks on_task_instance_failed(previous_state, task_instance, error), on_dag_run_failed(dag_run, msg) and on_dag_run_success(dag_run, msg), and hookimpl from airflow.listeners. A state set by hand passes another task instance class. The page does not list the values of msg.
- 2026-12-28, https://airflow.apache.org/docs/apache-airflow/3.3.0/administration-and-deployment/plugins.html: version 3.3.0, a plugin derives from airflow.plugins_manager.AirflowPlugin, needs a name and lists its listeners.
- 2026-12-28, https://airflow.apache.org/docs/apache-airflow/3.3.0/howto/connection.html: version 3.3.0, a connection can be given as the variable AIRFLOW_CONN_ and its id in capitals, with JSON as its value.
- 2026-12-28, the source of Airflow at tag 3.3.0, `airflow-core/src/airflow/models/dagrun.py`: a failed run passes the msg task_failure or all_tasks_deadlocked, get_previous_dagrun takes the session and gives the run with the logical date before, and a commit of its own is made only when no session is passed.
- 2026-12-28, the source of Airflow at tag 3.3.0, `airflow-core/src/airflow/jobs/scheduler_job_runner.py`: a run past its timeout passes the msg timed_out, the run hooks are called inside the scheduler, and a commit in its loop that it did not ask for raises an error.
- 2026-12-28, the source of Airflow at tag 3.3.0, `airflow-core/src/airflow/api_fastapi/core_api/services/public/dag_run.py`: a run marked by hand passes an empty msg.
- 2026-12-28, the source of Airflow at tag 3.3.0, `airflow-core/src/airflow/models/taskinstance.py`: clearing adds one to clear_number of the run and sets max_tries to the try number plus the retries, a task is out of tries when its try number is above max_tries, and the scheduler passes a failure as text.
- 2026-12-28, the source of Airflow at tag 3.3.0, `task-sdk/src/airflow/sdk/execution_time/task_runner.py`: the worker calls on_task_instance_failed for a retry too, and log_url is the base url followed by /dags, /runs and /tasks.
- 2026-12-28, the source of Airflow at tag 3.3.0, `task-sdk/src/airflow/sdk/execution_time/supervisor.py`: worker and scheduler both look for a connection in the environment first, and a task whose process was killed is reported without a listener call.
- 2026-12-28, the source of Airflow at tag 3.3.0, `airflow-core/src/airflow/secrets/metastore.py` and `airflow-core/src/airflow/utils/session.py`: a connection read from the database without a session shares the session of its thread, and commits and closes it.
- 2026-12-28, the source of Airflow at tag 3.3.0, `airflow-core/src/airflow/ui/src/router.tsx`: the page of a run is dags/:dagId/runs/:runId.
- 2026-12-28, https://raw.githubusercontent.com/apache/airflow/constraints-3.3.0/constraints-3.12.txt: Airflow 3.3.0 on Python 3.12 is released with the Slack provider 9.10.2 and the SMTP provider 3.0.1.
- 2026-12-28, https://airflow.apache.org/docs/docker-stack/changelog.html: the image has the SMTP provider by default since 2.8.3. https://airflow.apache.org/docs/docker-stack/build-arg-ref.html names the Slack provider in the default extras of 3.4.1.
- 2026-12-28, https://airflow.apache.org/docs/apache-airflow-providers-slack/stable/_api/airflow/providers/slack/hooks/slack/index.html, and the source at tag providers-slack/9.10.2: SlackHook takes the token from the password of the connection, and call sends a method with a JSON body.
- 2026-12-28, https://airflow.apache.org/docs/apache-airflow-providers-smtp/stable/connections/smtp.html, and the source of the hook at tag providers-smtp/3.0.1: SmtpHook is used with `with`, send_email_smtp takes to, subject and html_content, the sender is from_email in the extra, and port 587 needs disable_ssl.
- 2026-12-28, https://docs.slack.dev/reference/methods/chat.postMessage/: the method takes channel and text as JSON with a bearer token, and a bot needs the scope chat:write.
- 2026-12-28, the source of Airflow at tag 3.3.0, `task-sdk/src/airflow/sdk/execution_time/supervisor.py`: a process that is still busy after its task reported a final state is stopped after [core] task_success_overtime, and the listeners run in that time.
- 2026-12-28, https://airflow.apache.org/docs/apache-airflow/3.3.0/configurations-ref.html: version 3.3.0, task_success_overtime is 20 seconds by default.
- 2026-12-28, the source of slack_sdk at tag v3.43.0, `slack_sdk/web/base_client.py` and `slack_sdk/http_retry/builtin_handlers.py`: without retry_handlers the client tries a failed connection once more, and an empty list turns that off.
- 2026-12-28, https://docs.slack.dev/messaging/formatting-message-text/: &, < and > are control characters and are written as HTML entities.
- 2026-12-28, the source of Airflow at tag 3.3.0, `airflow-core/src/airflow/timetables/trigger.py`: without catch-up the next run of CronTriggerTimetable is the latest cron time that has passed, or a later one, so the newest missed night starts by itself.
- 2026-12-28, the source of Airflow at tag 3.3.0, `airflow-core/src/airflow/models/backfill.py`: a backfill leaves out a date whose run has not finished, and clears a finished run to run it again.
- 2026-12-28, https://fivetran.com/docs/rest-api/api-reference/connections/sync-connection: POST /v1/connections/{connectionId}/sync starts a sync, force false leaves a running one alone, and data.result is STARTED, PAUSED, INCOMPLETE, ALREADY_RUNNING or NOT_STARTED.
- 2026-12-28, https://fivetran.com/docs/rest-api/api-reference/connections/connection-details: GET /v1/connections/{connectionId} gives data.succeeded_at, the UTC time of the last successful sync, or null when there was none, and data.failed_at beside it.
- 2026-12-28, https://fivetran.com/docs/rest-api/getting-started: the key and the secret go into basic authentication, and every request sends Accept. The page still writes /v1/connectors in two places. The code uses /v1/connections, the name on the two reference pages above.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/info-schema/columns: the view has table_schema, table_name and column_name, and shows only the objects the current role has a privilege on.
- 2026-12-28, https://hub.docker.com/r/apache/airflow/tags: the tag 3.3.0-python3.12 exists, and so do 3.3.1 and 3.3.2. The image stays on 3.3.0, the version whose source the DAG and the plugin were written against.
- 2026-12-28, https://airflow.apache.org/docs/apache-airflow/3.3.0/docker-compose.yaml: version 3.3.0, the services, health checks and settings the Compose file starts from.
- 2026-12-28, https://airflow.apache.org/docs/docker-stack/build-extending.html: version 3.4.1, a second virtualenv with its own requirements, DAGs copied with --chown=airflow:root, and root only for the commands that need it.
- 2026-12-28, the source of Airflow at tag 3.3.0, `Dockerfile` and `scripts/docker/entrypoint_prod.sh`: the image runs as user 50000 in group 0 and leaves the examples out, a first word that is no shell is passed to airflow, and _AIRFLOW_DB_MIGRATE and _AIRFLOW_WWW_USER_CREATE act before that command. A migration that fails does not stop the entrypoint, so the command after it does.
- 2026-12-28, https://airflow.apache.org/docs/apache-airflow/3.3.0/administration-and-deployment/pools.html and the page of the command line for 3.3.0: airflow pools set takes a name, the slots and a description. The source of `api/client/local_client.py` creates the pool or updates it.
- 2026-12-28, https://airflow.apache.org/docs/apache-airflow/3.3.0/configurations-ref.html: AIRFLOW__API__BASE_URL is the address links are built from, and the JWT secret has to be the same for the scheduler and the API server.
- 2026-12-28, the source of Airflow at tag 3.3.0, `airflow-core/src/airflow/cli/commands/dag_command.py`: dags list and dags list-import-errors read the metadata database, dags reserialize fills it from the DAG folder, and list-import-errors exits with 1 when it finds one.
- 2026-12-28, the source of Airflow at tag 3.3.0, `airflow-core/src/airflow/jobs/scheduler_job_runner.py`, read again: on a run timeout every unfinished task is set to skipped, and its start date stays.
- 2026-12-28, the source of the SMTP provider at tag providers-smtp/3.0.1, `hooks/smtp.py`: the loops run from 1 to retry_limit, so a retry_limit of 1 is one try.
- 2026-12-28, https://docs.docker.com/compose/how-tos/environment-variables/variable-interpolation/: ${NAME:?text} stops Compose when a variable is empty, and a value in single quotes is taken literally.
- 2026-12-28, https://docs.docker.com/build/concepts/context/: the last line of .dockerignore that matches a file decides, and ! takes a file back in.
- 2026-12-28, https://docs.docker.com/build/ci/github-actions/cache/ and https://github.com/docker/build-push-action: setup-buildx-action@v4 and build-push-action@v7, load to use the image in the job, and the cache of GitHub Actions with cache-from and cache-to type=gha.
- 2026-12-28, https://docs.docker.com/build/ci/github-actions/build-summary/: the build action uploads a build record as an artifact of the run, and DOCKER_BUILD_RECORD_UPLOAD set to false in the env of the step turns that off.
- 2026-12-28, https://github.com/compose-spec/compose-spec/blob/main/spec.md, section Env_file format: in the file of env_file, values without quotes and in double quotes have their variables replaced, values in single quotes are used literally, a quote is escaped with a backslash, and a # after a space starts a comment in a value without quotes. The page of Docker on interpolation adds that a variable that is not set becomes an empty string.
- 2026-12-28, https://airflow.apache.org/docs/apache-airflow/3.3.0/cli-and-env-variables-ref.html and https://airflow.apache.org/docs/apache-airflow/3.3.0/configurations-ref.html: airflow dags unpause takes the id of the DAG, and dags_are_paused_at_creation is True by default. The source of `dag_command.py` prints No paused DAGs were found when nothing changes.
- 2026-12-28, https://filesystem-spec.readthedocs.io/en/latest/api.html: `mv` moves files from one location to another. The page does not say that a move is atomic, on a local disk or on object storage.
- 2026-12-28, the installed fsspec 2026.9.0 and gcsfs 2026.10.2 source, `fsspec/implementations/local.py`, `fsspec/spec.py` and `gcsfs/core.py`: on a local disk `mv` is `shutil.move`, which renames within one disk. The general `mv` copies and then removes. gcsfs asks Cloud Storage to move an object within one bucket, and copies and removes it if that fails.
- 2026-12-28, https://airflow.apache.org/docs/apache-airflow/3.3.0/configurations-ref.html and https://airflow.apache.org/docs/task-sdk/stable/api.html, read again: dags_are_paused_at_creation is True, and a DAG that does not set is_paused_upon_creation follows it.
- 2026-12-28, https://airflow.apache.org/docs/apache-airflow/3.3.0/howto/usage-cli.html and https://airflow.apache.org/docs/apache-airflow/3.3.0/cli-and-env-variables-ref.html: version 3.3.0, airflow db clean takes clean-before-timestamp, skip-archive and yes, it exits with 0 when a table could not be cleaned unless error-on-cleanup-failure is set, it keeps the latest scheduled run of each DAG, and the page advises a backup before it. The dump of the night before is that backup.
- 2026-12-28, the source of Airflow at tag 3.3.0, `task-sdk/src/airflow/sdk/execution_time/supervisor.py`, read again: the process of a task gets AIRFLOW__DATABASE__SQL_ALCHEMY_CONN set to airflow-db-not-allowed:///, and a command it starts inherits that.
- 2026-12-28, the source of Airflow at tag 3.3.0, `airflow-core/src/airflow/cli/simple_table.py` and `cli/commands/dag_command.py`, read again: the plain output has a header line, dag_id is the first column, and the list is sorted by it.
- 2026-12-28, the source of Airflow at tag 3.3.0, `airflow-core/src/airflow/timetables/trigger.py`, read again: with a start date in the past and no catch-up, the first run is the latest cron time that has passed.
- 2026-12-28, https://airflow.apache.org/docs/apache-airflow-providers-standard/stable/operators/bash.html: a command that ends in .sh is taken for the name of a template file and fails with Jinja template not found.
- 2026-12-28, the source of Airflow at tag 3.3.0, `Dockerfile`, read again: the image installs the PostgreSQL client from the PostgreSQL package index without a version. https://www.postgresql.org/docs/16/app-pgdump.html: pg_dump reads servers older than itself and refuses a newer one.
- 2026-12-28, https://learn.microsoft.com/en-us/entra/identity/managed-identities-azure-resources/how-to-use-vm-token: a machine asks 169.254.169.254 for a token with the header Metadata:true, the api-version 2018-02-01 and the resource, and the answer holds access_token. The page does not say whether a container reaches that address.
- 2026-12-28, https://learn.microsoft.com/en-us/rest/api/storageservices/put-blob: the request overwrites a blob of the same name, needs x-ms-version and x-ms-blob-type, and the narrowest built-in role is Storage Blob Data Contributor.
- 2026-12-28, https://learn.microsoft.com/en-us/rest/api/storageservices/authorize-with-azure-active-directory: the resource is https://storage.azure.com/, and the token goes into an Authorization header with the scheme Bearer.
- 2026-12-28, https://curl.se/docs/manpage.html: `--header @-` reads headers from standard input, which keeps the token out of the command line, `--upload-file` sends a PUT, and `--max-time` is the longest a transfer may take, in seconds.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/sql/create-clone, read again: cloning a database needs USAGE on it and SELECT on its tables, and leaves out the objects the role has no privilege on.
- 2026-12-28, https://docs.snowflake.com/en/user-guide/object-clone: the clone of a database keeps the grants on the schemas and tables in it and not those on the database itself, and a table whose policy is in the same database gets the cloned policy.
- 2026-12-28, https://docs.snowflake.com/en/sql-reference/sql/create-database: or replace drops the old database and creates the new one in one transaction, and the dropped one stays in Time Travel, where its storage is billed. The page has no COPY GRANTS for a database.
- 2026-12-28, https://docs.getdbt.com/reference/global-configs/indirect-selection: by default a test runs when one of its tables is selected, and with buildable only when all of them are selected or are ancestors of a selected one.
- 2026-12-28, https://docs.getdbt.com/reference/commands/source: source freshness takes `--select source:<name>`.
- 2026-12-29, https://docs.getdbt.com/reference/global-configs/behavior-changes: the flag source_freshness_run_project_hooks came with 1.8.0, is true by default since 1.10.0 and is gone in 2.0, where the hooks always run after source freshness. False under `flags` in `dbt_project.yml` opts out.
- 2026-12-29, https://docs.getdbt.com/reference/deprecations: with that flag at false and a hook in the project, each source freshness prints the warning SourceFreshnessProjectHooksNotRun.
- 2026-12-29, https://docs.getdbt.com/reference/commands/build: a failed test on a model skips everything downstream of it. The installed dbt-core 1.10.23, `dbt/task/build.py`, skips after a failed model too.
- 2026-12-29, https://fivetran.com/docs/rest-api/api-reference/connections/sync-connection, read again: the results of a start are STARTED, PAUSED, INCOMPLETE, ALREADY_RUNNING and NOT_STARTED.
- 2026-12-29, https://airflow.apache.org/docs/apache-airflow/3.3.0/cli-and-env-variables-ref.html and https://airflow.apache.org/docs/apache-airflow/3.3.0/core-concepts/dags.html: airflow dags pause takes the id of the DAG. In a paused DAG a running task completes and the tasks after it wait until the DAG is unpaused.
- 2026-12-29, https://healthchecks.io/docs/configuring_checks/: a check with a Cron schedule takes a cron expression, a time zone and a grace time, which is how long to wait before the alert for a late check.
- 2026-12-29, https://docs.docker.com/reference/cli/docker/compose/exec/: exec runs a command in the running container of a service and allocates a terminal by default.
- 2026-12-29, https://docs.docker.com/reference/cli/docker/compose/up/: when the configuration or the image of a service has changed, up stops its container and makes a new one, and keeps the mounted volumes.
- 2026-12-29, https://docs.docker.com/reference/cli/docker/buildx/build/: `-f` names the Dockerfile, `-t` the image, and `--build-arg` sets a value the Dockerfile reads with ARG.
- 2026-12-29, https://docs.github.com/en/actions/reference/workflows-and-actions/contexts: `secrets` is available in the outputs and the env of a job and in the inputs of a step, and not in an `if` of a job or a step. `needs` is available in both.
- 2026-12-29, https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows: `pull_request` has the activity type `closed`, a workflow does not run on a pull request with a merge conflict, and the ref of a closed pull request is its merge branch when it was not merged and the target branch when it was.
- 2026-12-29, https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency: a group holds one running job or workflow of the repository, whatever the workflow, and `cancel-in-progress` stops the one that runs.
- 2026-12-29, https://docs.github.com/en/actions/reference/workflows-and-actions/variables: a line written to the file `GITHUB_ENV` sets a variable for the later steps, and the directory `RUNNER_TEMP` is emptied at the beginning and end of each job.
- 2026-12-29, https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry: the login is `docker login ghcr.io -u USERNAME --password-stdin`, a package published by a workflow with `GITHUB_TOKEN` is linked to its repository, and the first publish is private by default.
- 2026-12-29, https://docs.github.com/en/packages/managing-github-packages-using-github-actions-workflows/publishing-and-installing-a-package-with-github-actions: the job needs the permission `packages: write`. This page says that a package made with `GITHUB_TOKEN` takes the visibility of the repository, which differs from the page above, so the visibility is checked after the first push.
- 2026-12-29, https://docs.github.com/en/pages/getting-started-with-github-pages/what-is-github-pages: a project site is served at `<owner>.github.io/<repositoryname>`. The page does not say what a site that was never published answers.
- 2026-12-29, https://github.com/actions/download-artifact/blob/v4/README.md and `src/download-artifact.ts` at v4: `pattern` is a glob matched with Minimatch, and `merge-multiple` puts all matches in one folder.
- 2026-12-29, https://github.com/actions/upload-artifact/blob/v4/README.md: `compression-level: 0` is recommended for large files that do not compress, and `retention-days` shortens the 90 days.
- 2026-12-29, https://github.com/actions/runner-images/blob/main/images/ubuntu/Ubuntu2404-Readme.md: the image holds `shellcheck` 0.9.0.
- 2026-12-29, https://github.com/koalaman/shellcheck/blob/master/shellcheck.1.md: `-f gcc` prints one line per finding.
- 2026-12-29, https://docs.docker.com/reference/cli/docker/image/save/ and https://docs.docker.com/reference/cli/docker/image/load/: `docker save` writes an image to standard output, which can go through gzip, and `docker load --input` reads the compressed file.
- 2026-12-29, https://docs.docker.com/reference/cli/docker/login/: `--password-stdin` takes the password from standard input.
- 2026-12-29, https://curl.se/docs/manpage.html, read again: `--retry` repeats a transfer after a timeout or a status such as 429 or 503, and `-w '%{http_code}'` prints the last status.
- 2026-12-29, https://docs.getdbt.com/reference/commands/clone: `dbt clone` copies the selected nodes from the state to the target schemas, as a zero-copy clone on Snowflake, and takes `--select` and `--state`.
- 2026-12-29, https://docs.getdbt.com/best-practices/clone-incremental-models: the clone of the changed incremental models is the first step of a CI job, before `dbt build --select state:modified+`. Without `state:old` a new model only logs that no relation was found.
- 2026-12-29, https://docs.getdbt.com/reference/node-selection/defer: `--defer` needs `--state`, and a model that is not selected and does not exist in the target is read from the state.
- 2026-12-29, https://docs.getdbt.com/reference/node-selection/methods and https://docs.getdbt.com/reference/node-selection/state-comparison-caveats: `state:modified` holds new and changed nodes and ignores the database and schema a target gives them, and a changed variable or environment variable is not seen.
- 2026-12-29, https://docs.snowflake.com/en/sql-reference/info-schema/schemata, https://docs.snowflake.com/en/sql-reference/functions/startswith and https://docs.snowflake.com/en/sql-reference/sql/drop-schema: the view lists the schemas the role has a privilege on, `startswith` compares two texts, and `drop schema if exists` succeeds when the schema is gone and drops the tables in it.
- 2026-12-29, https://docs.snowflake.com/en/user-guide/resource-monitors: a monitor at its limit suspends its warehouses, and they cannot be resumed until the quota is raised or the next interval starts. The page does not give the error a statement then gets.
- 2026-12-29, the same page: SUSPEND waits for the running statements, and notifications are off until an account administrator turns them on in Snowsight.
- 2026-12-29, https://docs.snowflake.com/en/sql-reference/sql/create-resource-monitor: a monitor takes several triggers, among them ON 75 PERCENT DO NOTIFY.
- 2026-12-29, https://docs.snowflake.com/en/sql-reference/sql/alter-resource-monitor: TRIGGERS replaces every trigger the monitor had, so the script names both again.
- 2026-12-29, the installed snowflake-connector-python 5.4.0, the texts in its compiled core: `Session expired - reauthentication required` and `Server reported the session no longer exists`. The core renews an expired session token by itself, so the first is seen only when that fails.
- 2026-12-29, the source of Airflow at tag 3.3.0, `airflow-core/src/airflow/serialization/definitions/dag.py`, `airflow-core/src/airflow/models/taskinstance.py` and `airflow-core/src/airflow/api_fastapi/core_api/services/public/task_instances.py`: the UI's change of a task's state clears the tasks after it that are failed or upstream_failed, and clearing puts a finished run back to queued and raises its clear_number.
- 2026-12-29, https://docs.snowflake.com/en/user-guide/object-clone, read again: the clone of a database inherits the privileges on the objects in it, and the clone itself does not inherit those on its source. The page does not say what happens to the ownership of the tables.
- 2026-12-29, https://docs.snowflake.com/en/sql-reference/sql/grant-privilege: `grant usage on database <name> to role <name>`.
- 2026-12-29, https://airflow.apache.org/docs/apache-airflow/3.3.0/cli-and-env-variables-ref.html, read again: `dags trigger` takes `--logical-date`, a run of a paused DAG stays queued, and `dags state` takes the DAG and a logical date.
- 2026-12-29, the source of Airflow at tag 3.3.0, `airflow-core/src/airflow/cli/commands/dag_command.py`, `airflow-core/src/airflow/models/dagrun.py`, `airflow-core/src/airflow/utils/state.py` and `airflow-core/src/airflow/jobs/scheduler_job_runner.py`: `dags list-import-errors` reads the metadata database and exits with 1 when there is an error, `dags reserialize` reads the DAG folder into it, the table `dag_run` has the columns dag_id, run_id and state, the states are queued, running, success and failed, and the scheduler looks for a run with the same logical date before it creates one.
- 2026-12-29, https://www.postgresql.org/docs/16/app-psql.html: `--tuples-only` and `--no-align` leave out headings, the row count and the padding, and `--command` runs one statement.
- 2026-12-29, https://learn.microsoft.com/en-us/cli/azure/vm/run-command: `az vm run-command invoke` takes `--resource-group`, `--name`, `--command-id RunShellScript` and `--scripts`.
- 2026-12-29, https://learn.microsoft.com/en-us/azure/virtual-machines/linux/run-command: a script runs as an elevated user, for 90 minutes at most, one at a time, and only the last 4,096 bytes of the output come back. It needs the right to `runCommands/write`, which Virtual Machine Contributor has.
- 2026-12-29, https://learn.microsoft.com/en-us/rest/api/compute/virtual-machines/run-command: the answer is a list named value, and each entry has a message.
- 2026-12-29, https://github.com/Azure/login: v3 is the current major version, and the OIDC sign-in takes client-id, tenant-id and subscription-id and needs `id-token: write`.
- 2026-12-29, https://docs.github.com/en/actions/reference/security/oidc: for a job with an environment the subject is `repo:<owner>/<repository>:environment:<name>`.
- 2026-12-29, https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments: a workflow that names an environment that does not exist creates it without protection rules.
- 2026-12-29, https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency, read again: a group keeps one pending run, and a newer one replaces it.
- 2026-12-29, https://github.com/actions/deploy-pages and https://github.com/actions/upload-pages-artifact, both at v5: the job needs `pages: write` and `id-token: write` and should name the environment `github-pages`, and `path` is the folder that is published.
- 2026-12-29, https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site: the source GitHub Actions is chosen under Settings, Pages, Build and deployment.
- 2026-12-29, https://docs.getdbt.com/reference/commands/cmd-docs: `dbt docs generate` writes the site into the target folder.
- 2026-12-29, https://docs.docker.com/reference/cli/docker/buildx/imagetools/inspect/: shows an image in the registry without pulling it.
- 2026-12-29, https://docs.docker.com/reference/cli/docker/compose/ and its pages for up, pull, exec and down: `-p` names the project, `--env-file` the file with the values, `up --detach --wait` returns when the services are running or healthy, `exec` takes `-T` and `--workdir`, and `down --volumes` removes the named volumes.
- 2026-12-29, the source of Docker Compose, `pkg/compose/start.go`: `--wait` waits for the end of a service that others wait for with service_completed_successfully, such as `airflow-init`, and for the health of the others.
- 2026-12-29, https://docs.docker.com/compose/how-tos/environment-variables/variable-interpolation/: a variable of the shell wins over the file of `--env-file`.
- 2026-12-29, https://git-scm.com/docs/git-merge, https://git-scm.com/docs/git-reset, https://git-scm.com/docs/git-worktree and https://git-scm.com/docs/git-rev-parse: `merge --ff-only` refuses when it cannot move forward, `reset --keep` stops when a file it would change has local edits, `worktree add --detach` checks a commit out in a second folder, and `rev-parse --verify` fails on a name that does not exist.
- 2026-12-29, https://www.sudo.ws/docs/man/sudo.man/: `-u` runs a command as another user and `-H` sets HOME to that user's folder.
- 2026-12-29, https://docs.snowflake.com/en/sql-reference/sql/create-semantic-view and https://docs.snowflake.com/en/user-guide/security-access-control-overview: creating a semantic view needs CREATE SEMANTIC VIEW on the schema and SELECT on the tables, and the role that created a schema owns it and has every privilege on it.
- 2026-12-29, https://docs.github.com/en/actions/concepts/security/secrets: the log of a job shows a secret that the job uses as masked. This is not guaranteed for a value that was changed on the way.
- 2026-12-29, https://docs.github.com/en/actions/concepts/workflows-and-actions/variables: a variable is not masked in the log.
- 2026-12-29, https://mermaid.js.org/syntax/entityRelationshipDiagram.html: an entity takes an alias in square brackets, an attribute line is a type, a name and the keys `PK` and `FK`, and `|o`, `||` and `o{` stand for zero or one, exactly one and zero or more.
- 2026-12-29, https://mermaid.js.org/syntax/flowchart.html: the label of an arrow stands between pipes, and the text of a node may stand in quotes. The page does not describe `<br/>` in a node.
- 2026-12-29, https://docs.github.com/en/get-started/writing-on-github/working-with-advanced-formatting/creating-diagrams: GitHub draws a code fence with the language `mermaid`. The page names no Mermaid version.
- 2026-12-29, https://docs.databricks.com/aws/en/lakehouse/medallion: bronze holds raw data, silver validated and cleaned data, and gold data modelled for reporting, which may be a dimensional model.
- 2026-12-29, https://docs.getdbt.com/best-practices/how-we-structure/1-guide-overview: the three layers staging, intermediate and marts, and what each is for.
- 2026-12-29, https://www.kimballgroup.com/data-warehouse-business-intelligence-resources/kimball-techniques/dimensional-modeling-techniques/ and its pages on periodic snapshot fact tables and conformed dimensions: the names of the table types. A periodic snapshot has one row per period, and a conformed dimension is shared by several fact tables.
- 2026-12-29, https://docs.getdbt.com/reference/resource-configs/where: `where` stands under the `config` of one test and filters the model the test is attached to. dbt puts a filtered subquery in the place of that model.
- 2026-12-29, https://docs.getdbt.com/reference/resource-properties/data-tests: a `relationships` test takes `to` and `field` under `arguments`, may have a `config` block beside it, and leaves out empty values.
- 2026-12-29, https://mermaid.js.org/syntax/entityRelationshipDiagram.html: an attribute with two keys separates them with a comma, as in `PK, FK`.
- 2027-01-02, https://supabase.com/docs/guides/deployment/branching/github-integration: with "Deploy to production" on, a push or merge to the production branch applies the new files of `supabase/migrations`.
- 2027-01-02, https://supabase.com/docs/guides/deployment/database-migrations: applied migrations are tracked in `supabase_migrations.schema_migrations`, and a change made in the SQL editor bypasses that history.
- 2027-01-02, https://fivetran.com/docs/connectors/databases/postgresql: an empty new column is synced only after another data change to the table.
