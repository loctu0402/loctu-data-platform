# loctu-data-platform

[![ci](https://github.com/loctu0402/loctu-data-platform/actions/workflows/ci.yml/badge.svg)](https://github.com/loctu0402/loctu-data-platform/actions/workflows/ci.yml)
![BigQuery](https://img.shields.io/badge/BigQuery-1f2937?logo=googlebigquery&logoColor=white)
![dbt](https://img.shields.io/badge/dbt_1.10-1f2937?logo=dbt&logoColor=white)
![Airflow](https://img.shields.io/badge/Airflow-1f2937?logo=apacheairflow&logoColor=white)
![Claude Code](https://img.shields.io/badge/Claude_Code-1f2937?logo=anthropic&logoColor=white)

An end-to-end analytics engineering monorepo for a fictional super-app with two businesses: a savings wallet and a cloud-kitchen delivery operation. It follows the way I build at work. One repository holds the dbt models, the orchestration code and the daily report, along with the knowledge base and golden questions the AI agent is held to. A model change therefore ships together with its definitions and its tests.

![architecture](docs/architecture.svg)

## Where this is going

The repo is moving from the BigQuery stack shown by the badges to dbt on Snowflake, in the steps [docs/architecture.md](docs/architecture.md) describes. dbt already targets Snowflake, and every silver and gold model is Snowflake SQL. The Snowflake setup scripts, the access policies, the semantic views, the raw loader and the history export are in the repo too. Neither they nor the models have run on a warehouse yet. The legacy pipeline, with its loader, DAG, Cube models and release scripts, has moved to its own repository, [airflow-bigquery-legacy](https://github.com/loctu0402/airflow-bigquery-legacy).

## What is here

| Path | What it does |
|---|---|
| `ingestion/` | Generates the client's sources with synthetic data, fetches the ops sheet and the public feeds, and loads them into Snowflake. |
| `supabase/migrations/` | The schema of the source database, one file per change. The Supabase GitHub integration applies a new file on a merge to `main`, and its first deploy ran on 2027-01-02. Each day `tools/source_schema.py` compares the database with these files. |
| `migration/` | The one-off export of the kitchen history from BigQuery, the [inventory](migration/inventory.md) of the legacy stack, `parity.yml` with the tables and columns to compare, and the [cutover runbook](migration/cutover.md). |
| `dbt/` | Models in three layers, with Snowflake as the target. Silver cleans and joins, gold holds the contracted marts. `models/one_to_one/` holds one model per legacy script until the cutover. |
| `airflow/dags/` | Six DAGs, each a list of steps in `platform_tasks.py`: the nightly run, the orders of the day, the maintenance, the clone of the test databases and two simulators that write the client's sources. `platform_dates.py` turns a run's logical date into the as-of date. No Airflow has run them yet. |
| `ops/maintenance/` | The disk check and the dump of the Airflow database that the maintenance DAG calls. |
| `airflow/Dockerfile`, `ops/compose/` | The image that holds Airflow, a second Python for dbt and the tools, and the repo's code, and the Compose stack that runs it on one machine. CI builds the image. The stack has not been started yet. |
| `ops/deploy/`, `ops/test/` | `apply.sh`, which applies a commit on the machine and rolls back, and `run.sh`, which runs a branch on a test stack beside production. Neither has run yet. |
| `report/` | Expected-value model and the daily report, by email and as a Slack card. A ledger keeps each channel to one send per as-of day. The dashboard is specified in [docs/dashboard-spec.md](docs/dashboard-spec.md). |
| `kb/` | Knowledge base per business area: one atom per metric, gold table and trap, a changelog and owners. |
| `docs/operations/` | [Pages for the people who run the platform](docs/operations/README.md): which accounts and services exist, the settings made by hand, how to check each one, the two MCP servers and where each secret lives. |
| `evals/` | Golden question set: a case template and 38 cases, each with gold SQL, a check SQL that recomputes the answer from silver and a rubric. |
| `snowflake/` | Setup scripts for roles, databases, cost limits, access policies and the MCP server, and the semantic views generated from the knowledge base. |
| `plugin/` | The analyst plugin for Claude Code: the address of the MCP server, three skills, a report template and a glossary generated from the knowledge base. |
| `tools/` | The CI rounds as small Python tools: detect, lint, structure, gate, ground, eval and report. `apply_semantic.py` creates the semantic views from their files, and `check_access.py` and `check_semantic.py` check the access rules and the semantic views on the warehouse. `parity.py` compares the legacy tables with the new ones for one day, and `migration_gate.py` measures one migration gate. |
| `.github/` | The CI workflow, the deploy workflow, the cleanup of a closed pull request and CODEOWNERS. |
| `.claude/skills/` | How the agent answers a question and how an engineer ships a model change. |

## How a day runs

The DAG `platform_daily` holds these steps. No Airflow has run them yet.

1. Fivetran and the raw loader land rows in the `RAW` database. dbt checks source freshness first and stops the run if a source is late.
2. Silver turns the ledger into one row per account per day with an end-of-day balance and a lifecycle state.
3. Gold builds the marts behind enforced contracts. Tests check that the balance moves only by booked flows, and that every `'all'` row of a cube equals the fact table.
4. The golden eval runs each question twice, once from gold and once from silver, and fails if the answers differ.
5. The report opens with net revenue against target per kitchen. A kitchen that opens during a month has no target for that month, so it has no row and the "All kitchens" row leaves its revenue out. The report then compares yesterday's flows with an expected value and a walk-forward control band. With `--mode send` it then sends the chat card and the email. It stops with exit code 1 if gold is not complete.

## Knowledge base

Each business area under `kb/` is a folder an analyst can browse. Its `index.md` routes to one atom per metric, one per gold table and one per trap, and a changelog records the dated events that move the numbers. A new atom starts from `kb/_template/`.

```
kb/
├── rules.md          answering rules for every area
├── _template/        index, metric, table, gotcha and changelog shapes
├── data_health/      1 metric, 1 table, 1 gotcha, changelog
├── savings/          6 metrics, 4 tables, 4 gotchas, changelog
│   ├── index.md
│   ├── metrics/      balance.md, net_flow.md, deposit_conversion.md, ...
│   ├── tables/       fct_savings_daily.md, agg_savings_flow_daily.md, ...
│   └── gotchas/      snapshots-read-the-last-day.md, ...
├── kitchen_ops/      6 metrics, 5 tables, 3 gotchas, changelog
└── market/           1 table, 2 gotchas, changelog
```

The frontmatter of a metric atom is the one machine-readable definition: model, type, numerator, denominator, filters, columns, grain and period rule. The body explains the same metric to a person, as in [the on-time delivery rate](kb/kitchen_ops/metrics/on_time_rate.md). The gates read the same file. The Source contract table must list exactly the frontmatter columns, and each of those columns must exist in the model's dbt contract. No gate compares the formula with the prose or the SQL example of its page. Each area names its owners in its index, and the gate fails when they differ from CODEOWNERS.

Five metrics carry `serve: semantic`. `make semantic` turns them into two Snowflake semantic views: [kitchen_revenue.sql](snowflake/semantic/kitchen_revenue.sql) with four kitchen metrics, and [load_health.sql](snowflake/semantic/load_health.sql) with the days on which a source did not arrive in full. The gate fails when a committed file is not what the atoms generate. `make glossary` does the same for the [glossary](plugin/kitchen-analytics/references/glossary.md) of the analyst plugin, which also holds the traps and the answering rules. `make manifest` writes [kb/manifest.yml](kb/manifest.yml), which names for each atom its links, its golden cases and the generated files it feeds, so that whoever prepares a change sees what moves with it.

An agent must not give a number over a day that loaded half its rows as if it were whole. `agg_load_health_daily` compares the rows of each day and source with the same weekday of the four weeks before and marks the day ok, short or missing. Each table atom names the sources behind it under `load_sources`, and rule 10 of `kb/rules.md` has the agent look those days up and name them with the number.

## Golden eval

The 38 cases live under `evals/golden/<area>/`, one file each, in the shape of `evals/template_case.yaml`. An answerable case holds the question as a stakeholder asks it and the expected SQL against gold. It also holds a check SQL that recomputes the answer from silver alone, and a rubric naming the metric, filters, grain and aggregation an answer must use. Six cases ask for something the KB does not hold, such as customer lifetime value, and the agent must refuse them.

`tools/eval_golden.py` has three stages: the cases, the answer key and the agent.

**Cases**, offline and in CI. The tool checks every case against the template and confirms that the expected SQL reads the metric's own model. It also confirms that the check never reads gold, that every metric has at least two cases and every area at least one refusal, and that no refusal asks for a metric the KB has since defined.

**Answer key**, with `make golden`. The tool runs both queries on Snowflake for one as-of date and fails when gold and silver differ by more than half a percent, or by more than 0.0001 for a value below 0.02.

**Agent**, with `make agent-eval`. A model reads the KB of one area and the question, and replies with one read statement on gold or a refusal. The tool refuses any other statement. It runs a valid one as `PLATFORM_ANALYST` and compares its answer with the expected one. For a miss it names the tables and columns the model did not read, and when no table is missing, a second call marks which parts of the rubric the query holds to. This stage runs by hand: it costs tokens, and two runs can differ. It has run with stand-ins for the model and the warehouse only. The first graded run comes once the warehouse exists, and there is no pass mark until that run gives a baseline. One run needs about 370,000 tokens by estimate, and `AGENT_TOKEN_CAP` stops it at 500,000 unless you set another cap.

```bash
pip install -r requirements-agent.txt
make agent-eval TARGET=staging AS_OF=YYYY-MM-DD   # or prod; needs ANTHROPIC_API_KEY and AGENT_MODEL
```

The stage refuses `TARGET=dev`, because `PLATFORM_ANALYST` can read nothing there. Of the users the setup scripts create, `PLATFORM_SVC`, `SIGMA_SVC` and `DEMO_ANALYST` hold that role. When the warehouse refuses a statement for a missing privilege, an exhausted resource monitor or an expired session, the run stops and exits with 1.

## CI rounds

Every pull request starts with `detect`, which maps each changed file to a unit and decides which rounds the change needs. A change to the KB alone never lints SQL, and a change to pages alone runs only lint and test. The lint, gate, ground and eval rounds run in order, and a failed round stops the ones after it.

```mermaid
flowchart LR
  pr[pull request] --> detect
  detect --> lint --> gate --> ground --> eval --> report
  detect --> test --> report
  detect --> structure --> report
  detect --> dag_check --> report
  gate --> dbt_ci --> report
  dag_check --> image --> report
```

| Round | What it checks | Runs when a change touches |
|---|---|---|
| lint | SQLFluff on dbt SQL, Python and shell syntax, `shellcheck` on the scripts under `ops/`, YAML, every golden SQL parsed as Snowflake, the port rules that keep warehouse code behind the adapters, no line in a SQL file that sets SQLFluff for that file alone, and no task number in the files the round reads | dbt, a golden case, airflow, ops, report, ingestion, `supabase/`, migration, tooling or a page such as `docs/`, `README.md` and `.claude/`. It reads the changed files, and every file after a tooling change. A change to `kb/`, `snowflake/`, `plugin/` or `tests/` alone does not start it |
| test | pytest for the Python and the Snowflake setup scripts, and the tests that read dbt files, the KB, the golden cases and the pages | dbt, the KB, a golden case, airflow, ops, report, ingestion, `supabase/`, migration, the Snowflake setup, the plugin, tests, tooling or a page |
| structure | the 29 checks of `dbt_project_evaluator` on the dbt graph, built into a DuckDB file on the runner: naming, layering, key tests, documentation, hard-coded references | dbt |
| gate | a typed, enforced contract on every gold model, KB atoms against their templates, definition of done, links and owners, semantic views, a plugin glossary and a manifest that match the KB, and a changelog entry for each gold model the change reaches, whether its own SQL changed, the SQL of a model or a seed that feeds it, a macro or `dbt_project.yml` | dbt, a KB area or a golden case |
| ground | every KB metric and table atom against the dbt contract columns and types | a KB area, or a model whose downstream reaches its tables |
| eval | golden cases offline, and live on production once CI has a Snowflake key | a KB area, its golden cases, or the models behind them |
| dbt_ci | the changed models and everything after them build on Snowflake with their tests, in schemas of that pull request. Unchanged models are read from production, and incremental ones start from a clone | dbt or tooling, on a pull request |
| dag_check | the Airflow image builds, and Airflow loads the DAGs of production and of the test stack and the alert plugin from it with the network off | `airflow/`, `ops/`, `.dockerignore`, `requirements.txt` or tooling. On `main` it runs for every push, so that each merge has its image |
| image | publishes the image `dag_check` checked to the GitHub container registry, tagged with the commit | when `dag_check` passed and no other round of that commit failed, `dbt_ci` aside |
| report | one table as the job summary and as a pull request comment, with the code owners of each unit | always |

Three parts wait for a setting, and the report says so in one line each. The live eval and `dbt_ci` need the secrets `SNOWFLAKE_ACCOUNT` and `SNOWFLAKE_PRIVATE_KEY`, the key of `PLATFORM_CI_SVC`. `image` needs the repository variable `PUBLISH_IMAGE` with the value `true`. None of them is set, so none of the three has run. When a pull request is closed, the workflow `pr_cleanup` drops the schemas `dbt_ci` built for it.

Set the two secrets after the first build of production, because the live eval reads its gold tables.

Every rule of every round is listed in [docs/checks.md](docs/checks.md), with its code line, an edit that breaks it and the message the tool prints. When a round fails, search that file for the message.

A dbt change routes through the manifest. `detect` finds the nodes a changed file defines and walks the manifest's `child_map` to everything downstream. An edit to `stg_kitchen__orders.sql` therefore gates and grounds `data_health`, `kitchen_ops` and `market`, names the exposures it reaches and leaves `savings` alone. A change to `tools/`, `.github/` or the Makefile runs every round on every area. `make plan` prints the same routing for your branch.

CODEOWNERS gives each KB area, golden area, the dbt project and the tooling their owners, and the report lists whom to ask for a review. This repo has one maintainer, so every line names the same account. One repository setting completes the approval path: branch protection on `main` that requires a code owner review and the `report` check.

## Design choices

- **Grain-safe aggregates.** Dashboard tables use `GROUP BY CUBE` and keep an `'all'` row for every cut, so distinct accounts are counted at each grain and never summed. On BigQuery the date goes inside the cube and is pinned with `HAVING GROUPING(date) = 0`.
- **Rates are never stored.** Each rate keeps its numerator and denominator, so any roll-up recomputes it correctly.
- **Balances are semi-additive.** A week or a month reads its last day, in SQL and in the knowledge base.
- **Contracts on every gold model.** A changed type or a dropped column fails the build before a dashboard sees it.
- **The knowledge base cannot drift.** CI fails when a metric reads a column outside its model's contract, when a table atom's columns or types differ from the contract, or when a metric has fewer than two golden cases.

## Deploy

A push to `main` deploys the image CI checked, once the environment `production` has its approval, and goes back to the commit and image from before when a step fails. A push to `staging` builds every model there. Until the repository holds the secrets, `deploy.yml` names the missing ones and deploys nothing. No deploy has run yet. The steps and the settings are in [docs/architecture.md](docs/architecture.md#deploy).

## Lineage

![lineage](docs/lineage.svg)

Generated from the dbt manifest with `make lineage`. The `one_to_one__` models stand in the staging column. They are the first step of the migration and leave at the cutover. The keys, the grain and the relationships of the gold tables are in [docs/erd.md](docs/erd.md).

## Run it

### On a laptop, with no warehouse

Every round except the live eval and `dag_check`, which needs Docker, runs offline. dbt parses with the Snowflake adapter without connecting, so no account or credentials are needed.

```bash
make install    # the Python requirements and the dbt packages
make check      # parse, lint, test, structure, gate, ground and eval on every file
make plan       # the units and rounds your branch touches against origin/main
```

Each round also runs alone: `make lint`, `make test`, `make structure`, `make gate`, `make ground` and `make eval`.

### The client's sources

The database needs the tables of `supabase/migrations/` first, as described in [docs/architecture.md](docs/architecture.md#a-schema-change-of-the-source), because the generator creates none. To fill the sources, run `make install` and then `make sources AS_OF=YYYY-MM-DD`. Both `sources` and the loader in [airflow-bigquery-legacy](https://github.com/loctu0402/airflow-bigquery-legacy) read `PLATFORM_PG_DSN`, the Postgres that holds the client's tables, and `PLATFORM_FILES_ROOT`, the folder for the wallet and app files. `sources` also writes the ops sheet, so it needs `PLATFORM_OPS_SHEET_ID` and `GOOGLE_APPLICATION_CREDENTIALS`, the key file of a service account that can edit that sheet.

### Snowflake setup

The account owner pastes `snowflake/setup/*.sql` into Snowsight in number order and then sets each service user's public key by hand. No tool runs these scripts, and `05_resource_monitor.sql` and part of `08_semantic_view.sql` need `ACCOUNTADMIN`. `08_semantic_view.sql` closes every Cortex model for the whole account. Snowflake has announced that it will remove the parameter `CORTEX_MODELS_ALLOWLIST`: if the script stops there because the parameter is gone, take that line out of the script and run the rest. `tools/check_access.py` then reports the parameter as unread for every role, so take its `ALLOWLIST` part out as well, and change the tests that pin the line and the check. From then on the check proves nothing about this limit, because an empty list of models passes, and the list of `SNOWFLAKE.PUBLIC` below is the only evidence. The masking and row access policies need Enterprise Edition. The owner also grants `PLATFORM_DEVELOPER` to their own user and sets a public key on that user. The client passes no passphrase, so the private key file is unencrypted: it stays outside the repo and only its owner can read it.

After script 08 the owner looks at two lists once, as `ACCOUNTADMIN`:

- `show grants to role PUBLIC` must have none of the rows below. Each one lets everyone read the query history, and with it the salt of the customer key.
- `show grants to application role SNOWFLAKE.PUBLIC` must not show `CORTEX-MODEL-ROLE-ALL`. No persona role can prove this from its own session.

| `privilege` | `granted_on` | `name` | What it is |
|---|---|---|---|
| `USAGE` | `DATABASE` | `SNOWFLAKE` | Imported privileges on that database. The list does not use the words "imported privileges" |
| `USAGE` | `DATABASE_ROLE` | `GOVERNANCE_VIEWER`, with or without `SNOWFLAKE.` in front | The one database role that opens the account's query history |
| `MONITOR` or `OPERATE` | `WAREHOUSE` | `PLATFORM_WH` or `PLATFORM_MCP_WH` | Every statement that ran on that warehouse |

Other rows with `DATABASE_ROLE`, such as `CORE_VIEWER` and `MONITORING_VIEWER`, are there by default. These rows are put together from Snowflake's pages, which print no row for the `SNOWFLAKE` database, and they have not been seen on an account. So the owner also tries it: after `use role PUBLIC` and `use secondary roles none`, `select count(*) from SNOWFLAKE.ACCOUNT_USAGE.QUERY_HISTORY` must be refused as not authorized. Any other answer, an error about a warehouse included, leaves the question open.

Two commands load the raw database. Both sign in with `SNOWFLAKE_ACCOUNT`, `SNOWFLAKE_USER` and `SNOWFLAKE_PRIVATE_KEY_PATH`, and use the user's default warehouse unless `SNOWFLAKE_WAREHOUSE` names one. They write to the database `RAW` unless `RAW_DATABASE` names another.

```bash
make raw AS_OF=YYYY-MM-DD     # wallet and app files, ops sheet and public feed snapshots
make history CUT=YYYY-MM-DD   # the kitchen tables up to the cut, exported from BigQuery once and then loaded
```

`make raw` reads the files under `PLATFORM_FILES_ROOT` and the snapshots under `PLATFORM_LANDING_ROOT`. `make history` writes its export under `PLATFORM_LANDING_ROOT`, and it needs `GCP_PROJECT_ID` and a Google Cloud sign-in to read the legacy bronze tables.

`make build AS_OF=YYYY-MM-DD` checks source freshness and then runs `dbt build` in `ANALYTICS_DEV`, in schemas that start with `DBT_DEV_SCHEMA` (`dbt_dev` by default). It signs in with the same variables and has not run yet. A build with `TARGET=staging` or `TARGET=prod` also needs `DBT_HASH_SALT`, and stops without it. `make golden TARGET=dev AS_OF=YYYY-MM-DD` runs the golden cases on that build, and `AS_OF=latest` takes the last day in gold. An `AS_OF` older than the last build fails case K14, because the monthly target table holds the running month only as of that build. `make report AS_OF=YYYY-MM-DD` reads the `gold` schema of the database `DW_DATABASE` names, `ANALYTICS` by default. It sends only when `REPORT_MODE` is `send`; otherwise it writes the HTML to `report/out/` and names the channels it would send. With no channel configured, a send stops with exit code 1. `python report/daily_report.py --as-of 2026-12-01 --mode dry-run --frames fixture` makes a dry-run from the files in `report/fixtures/`, with no warehouse. `make golden` and `make report` also need `SNOWFLAKE_ROLE`, and stop without it. Neither has run on Snowflake yet.

### Who reads what on Snowflake

Three demo people, one per role, sign in as themselves. The analyst reads the last three digits of a customer's phone, the phone reader the full number, and the kitchen partner only the rows of kitchen K03 and no savings. dbt sets the policies and grants the tables at the end of each `prod` or `staging` run, so these steps follow a build:

1. Create the semantic views: `python tools/apply_semantic.py`. It signs in as `PLATFORM_SVC` and takes the role `PLATFORM_TRANSFORMER`. A deploy runs it after its build.
2. Compare each metric of the views with gold: `python tools/check_semantic.py --as-of YYYY-MM-DD`. It needs `SNOWFLAKE_ROLE`, and `PLATFORM_TRANSFORMER` reads both sides.
3. Check what each role sees: `python tools/check_access.py --target prod`. It signs in as `PLATFORM_SVC`, which holds the three roles.
4. Check the same through the MCP server: `python tools/check_access.py --via mcp`. It reads the token of each demo person from `MCP_TOKEN_ANALYST`, `MCP_TOKEN_PII_READER` and `MCP_TOKEN_KITCHEN_PARTNER`.

None of these steps has run yet. [docs/architecture.md](docs/architecture.md#access) gives the full table of roles and the reason for each choice.

### The analyst plugin

The plugin is for an analyst who works in Claude Code and asks for a number in plain words. The assistant reads the semantic views through the MCP server and takes every definition from the glossary. The three skills answer a question about a number, find what drove a change and write the weekly report.

Nobody can sign in through it yet, so the commands below install the skills and not a working connection. The sign-in needs an OAuth security integration, which no setup script creates, and each person has to enter its client ID. [docs/architecture.md](docs/architecture.md#access) lists the two steps. The plugin has not been installed or run yet.

```bash
claude plugin marketplace add loctu0402/loctu-data-platform    # or the path of a local clone
claude plugin install kitchen-analytics@loctu-data-platform
```

The plugin puts `SNOWFLAKE_ACCOUNT` into the address of the server as it is written. Write it as `organization-account`, with a hyphen in place of each underscore: the account `demo_east` of the organization `example` is `example-demo-east`. `tools/check_access.py` replaces the underscores itself, so a value that works there can still give the plugin a wrong address. The plugin holds no account name and no credential, and each person signs in to Snowflake as themselves.

A skill is guidance and not a control. A person can ignore it and send any query, and what limits them is in the warehouse: the read-only tool, the timeout, the row cap and the two policies.

### What CI proves and what needs a warehouse

CI proves what can be checked without data, on GitHub-hosted runners. The dbt project parses and its SQL passes SQLFluff. Every gold model declares a typed contract, and every KB atom matches its template and its model's contract. The golden cases are well formed and cover every metric. The report and expected-value code pass their tests.

Everything that touches data needs a warehouse. Loading the raw database, building the models, comparing gold with silver on real rows and reading the numbers of the report all need Snowflake, and the build is where the contracts are enforced and the data tests run. The live eval in CI signs in to Snowflake as `PLATFORM_CI_SVC`. It is skipped while the repository has no `SNOWFLAKE_ACCOUNT` secret, and it has not run yet.

The data is synthetic and contains no real customers, orders or company figures. The public feeds are real, and the weather data is by [Open-Meteo.com](https://open-meteo.com/), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
