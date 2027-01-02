# Alerts: what each message means and what to do

Airflow sends three kinds of message: a task failed, a run failed without a failed task, and a run recovered. Healthchecks sends the fourth when the nightly run did not finish, because a stopped scheduler cannot report itself. The step `schema_notice` posts the fifth, `*Raw columns, <date>*`, to Slack when a raw table has a new column. Only the production stack sends messages. One plugin, `airflow/plugins/failure_alert.py`, sends the first three for every DAG. A failed task goes to Slack and email, a failed or recovered run to Slack.

A run of the nightly DAG, of the intraday load and of the two simulators is for one business day, the as-of. The nightly run of 2 December at 00:30 in Vietnam has the logical date `2026-12-02T00:30:00+07:00` and the as-of `2026-12-01`.

Run the commands below in a shell of the scheduler's container, the only one with the landing folder, the ledger and the keys. Open it on the machine, from the checkout:

```bash
docker compose -f ops/compose/docker-compose.yml exec airflow-scheduler bash
```

The commands use the example dates above, and none of them has run on an Airflow yet.

## Where the messages go

The plugin reads two connections from the environment of the Airflow processes, in Airflow's JSON form:

```text
AIRFLOW_CONN_PLATFORM_ALERTS={"conn_type": "slack", "password": "<bot token>", "extra": {"channel": "<channel>"}}
AIRFLOW_CONN_PLATFORM_ALERTS_EMAIL={"conn_type": "smtp", "host": "<host>", "port": 587, "login": "<user>", "password": "<password>", "extra": {"disable_ssl": true, "timeout": 5, "retry_limit": 1, "from_email": "<sender>", "to": "<recipient>"}}
```

In the env file of the Compose stack, put each JSON value in single quotes, like every other secret there. Compose then keeps a `$` or a `#` in a password as it is. Without them it replaces `$NAME` with the value of a variable, or with nothing.

`disable_ssl` belongs to port 587, where the connection starts plain and then switches to TLS. The Slack bot needs the scope `chat:write`.

Keep `timeout` and `retry_limit`. Airflow stops the process of a task 20 seconds after the task reported its result, and both messages have to be out by then. Slack gets 5 seconds and one try, set in the plugin. The mail server gets 5 seconds and one try, set here. If neither answers, that is 10 seconds together.

Do not create these connections in the Airflow UI: the messages about a run are sent from inside the scheduler, and reading a connection from the database there would break into the scheduler's own transaction. A message that cannot be sent is written to the log with `alert:` in front, and no task fails because of it.

The missed-run alarm is a check at Healthchecks, and `HEALTHCHECK_URL` in the env file is its ping address. Give the check a Cron schedule with the expression `30 0 * * *` and the time zone `Asia/Ho_Chi_Minh`, the schedule of `platform_daily`. Set the grace time to 6 hours 30 minutes: the ping is the last step, and a run may take 6 hours. A backfill run pings too, so on a day with a backfill look in the Airflow UI whether the nightly run succeeded.

## task-failed

A task used its last try and failed. The message names the first line of the error, the tasks that did not run and the log. A task that is one shell command often shows only its exit code, so the reason is in the log.

There is no message for a task whose process was killed from outside, for example when the machine ran out of memory, or for a task somebody marked as failed before its last try. The run then fails without a message, and the missing ping tells you.

First look at the state of every task of that run, then open the log from the link:

```bash
airflow tasks states-for-dag-run platform_daily 2026-12-02T00:30:00+07:00
```

Rerun when the cause is gone. This clears the task and everything after it, and Airflow starts them again for the same as-of:

```bash
airflow tasks clear platform_daily --task-regex '^load_raw$' --downstream --start-date 2026-12-02T00:30:00+07:00 --end-date 2026-12-02T00:30:00+07:00
```

Do not trigger a second run of a date while one is active. The report writes down each send after it is made, so two runs of the same date could both send it.

For `maintenance`, leave out `--downstream`. The dump comes after the cleanups, so it would run again and replace the file of that night, as described under [maintenance](#maintenance).

In the daytime, pause `orders_intraday` before you clear a task of `platform_daily`, as described under [Run the missed dates](#run-the-missed-dates).

A fix in the code reaches the tasks only with a new image. Build it and start the stack with it as in [The image and the stack](architecture.md#the-image-and-the-stack), then clear the task.

### platform_daily

- **`fetch_ops`** reads the ops sheet, and its failure stops the run. A line in the log that starts with `tab` says what is wrong in the sheet. Both tabs are checked before anything is written, so once the sheet is fixed it is enough to clear `fetch_ops` and everything after it. If the sheet had the right shape and wrong values, the snapshot of the day exists and a rerun keeps it. Write a new one beside it, then clear `load_raw` and everything after it:

  ```bash
  cd /opt/platform && /opt/pipeline/bin/python ingestion/fetch_sheets.py --as-of 2026-12-01 --refetch
  ```
- **`fetch_market`** reads public feeds and is the only task of the nightly run that may fail without stopping it. The message names the step and not the feed. The log names the feed near its start, in a line such as `feed weather failed: ...`. The rows of that feed are missing for the day until you fetch it again, as described under `missed-run`.
- **`sync_kitchen`** starts the Fivetran sync of the kitchen tables and waits up to 30 minutes for it to succeed. Nothing after it has run, so gold still holds the run before. The log says which case it is:
  - `the sync of ... failed at ...`: the reason is in Fivetran. Fix it there, then rerun.
  - `no sync of ... succeeded after ... within 1800 s`: the sync may still be running. Look in Fivetran. A rerun does not start a second sync beside a running one, it waits for that one.
  - `... did not start a sync: PAUSED` or `INCOMPLETE`: the connection is paused or its setup is not finished. Correct that in Fivetran, then rerun.
  - `Fivetran did not answer for ...` with a status: 401 points to the key or the secret in the env file. A running container keeps the old value, so correct it as in [Change a setting of the target](../migration/cutover.md#change-a-setting-of-the-target), then rerun. With `status none` no answer came, so try again later.
- **`load_raw`** stops when the files source has no partition for a day it has to load. The log ends with `FileNotFoundError` and the path of the missing file, such as `.../wallet/accounts/day=2026-12-01/part-0.parquet`. On the first load of an empty folder it reads `no wallet.accounts partition up to 2026-12-01 under <folder>`. The loader never skips a day on its own, because nobody would see the gap. Have the source write that day, then rerun the task. In this demo the generator is the source:

  ```bash
  cd /opt/platform && PLATFORM_PG_DSN="$(cat /opt/keys/platform_pg_dsn)" /opt/pipeline/bin/python ingestion/generate.py --as-of 2026-12-01
  ```

  It writes every day since the last one it wrote. It refuses a day older than that with `sources hold data through ...`, so it cannot write a file again that was deleted from an older day. The generator needs the credentials of the sources, which the nightly tasks do not use.
- **`schema_notice`** fails when a raw table lacks a column that the dbt sources declare. The log has one line per column, such as `RAW.KITCHEN.ORDERS lacks declared column STATUS`. The step only reads, so a rerun alone fails again. If every column of a table is listed, the table is gone or the role may not read it: create it or grant it. If one column is listed and a file of `supabase/migrations/` added it, the sync has not brought it yet: change a row of that table in the source, wait for the next sync and rerun. Otherwise ask the owner of the source whether it was renamed or dropped. Then either the source brings it back, or `dbt/models/bronze/_bronze__sources.yml` and the models that read it change and a new image is built.
- **`source_freshness`** fails when the newest row of a source arrived more than 36 hours before the step ran. Nothing has been built, so gold still holds the run before. The log names the table after `ERROR STALE`. `ERROR` alone means that the query failed, for example without a grant. A public feed (`market`) only gives a warning. A rerun helps only when new rows have arrived:
  - `kitchen`: the sync succeeded and brought no new order or delivery. Check that the client's database has new ones and that Fivetran syncs both tables, then clear `sync_kitchen` and everything after it.
  - `wallet`, `app` and `ops`: these rows come from `load_raw`. Look in its log for the table. If a line there starts with `no snapshot for ops_`, the landing folder has no snapshot of the ops sheet for that day, and `load_raw` would skip it again. Only `fetch_ops` writes it, so clear `fetch_ops` and everything after it. In every other case clear `load_raw` and everything after it.
- **`dbt_build`** fails when a model or a test fails. dbt tests each table right after it has built it and skips what depends on a failed one. So gold is mixed: the tables before the failure hold the new day, the tested one too, and the skipped ones hold the run before. The report has not been sent. The log names the model or the test. If the rows are wrong at the source, have them corrected and clear the step that loads them, `sync_kitchen` or `load_raw`, and everything after it. The ops sheet is different: the snapshot of the day exists already, so clearing `load_raw` alone loads the same rows again. Correct the sheet, write a new snapshot with `--refetch` as described under `fetch_ops`, then clear `load_raw` and everything after it. If the model is wrong, it takes a new image, then clear `dbt_build` and everything after it. A rerun replaces the rows of the same days. If the log names `on-run-end`, the step that sets the policies and grants failed at the end of the build, and readers may be refused on a table that was replaced. Correct the statement or the privilege it names, then clear `dbt_build` and everything after it. One test needs more: when `assert_staging_orders_match_fact` fails because an order was deleted at the source, use the repair in section 11 of [checks.md](checks.md).
- **`golden_eval`** fails when gold and a recompute from silver give two answers to the same question. Gold is built in full and one of its numbers is in doubt, and the report has not been sent. The log names the case, such as `K03: gold answers ..., silver recomputes ...`, and the case is in `evals/golden/`. The step only reads the warehouse, so a rerun alone gives the same answers. Find out which of the two is wrong. A wrong model takes a new image and a rerun from `dbt_build`, a wrong case a new image and a rerun from `golden_eval`.
- **`daily_report`** keeps one file per as-of and channel in `PLATFORM_LEDGER_ROOT`, and a rerun sends only the channels without a file. That folder has to outlive the container. If it is lost, a rerun sends everything again.
- **`parity`** writes one file per day and refuses to write it twice. When the two sides differ, the first try writes the file and fails, and the next tries say that the file exists. Read the log of the first try. After a fix, measure the day again by hand. A rerun of the task would fail again:

  ```bash
  cd /opt/platform && /opt/pipeline/bin/python tools/parity.py --as-of 2026-12-01 --rerun
  ```

  The failed task still holds `ping` back, because `ping` waits for a success of `parity`. When the rerun ends with 0 open lines in every layer, mark the task `parity` of that run as success in the Airflow UI. Airflow then clears `ping`, which was stopped with it, and the run ends as a success with a `recovered` message. Do not clear `parity`: the file of the day exists, so it would fail again. While the rerun still shows open lines, leave the task failed. The alarm then stays open, as it should.

  `day 2026-12-01 not measured: in layered, the target side holds data through 2026-11-30` means that the tables of one side do not end on the as-of, and no file was written. When the side ends earlier, its nightly build did not bring the day: repair that build, then clear `parity`. When the side ends later, a newer load has moved the tables past the day. That day can no longer be measured and the clean days in a row start again, so do the rerun after a fix before the next nightly build. `holds no data` means that every table with a day is empty on that side.

  After the cutover, measure a day again only at the time the [runbook](../migration/cutover.md#measure-a-day-again) names. `... is empty on both sides` in the log means that no file was written, because two empty tables or two missing numbers prove nothing. Look for the load or the model that brought no rows, repair it, then clear `parity`. `no gate is closed` in the log means that the image holds no gate file without open lines, as described in [The image and the stack](architecture.md#the-image-and-the-stack).
- **`ping`** tells Healthchecks that the run is complete, so the report step is done and every step before `ping` has succeeded, except perhaps `fetch_market`, whose failure has its own message. The log holds the error of `curl`. Either Healthchecks did not answer or `HEALTHCHECK_URL` is wrong. Correct a wrong address as in [Change a setting of the target](../migration/cutover.md#change-a-setting-of-the-target), because a running container keeps the old one. Then clear `ping`.

### orders_intraday

This DAG runs at 11:00, 15:00 and 20:00 and builds the orders of the day. When a step fails, a later load or the next nightly run builds the same orders again, so a cause that has gone needs no rerun. A cause that stays can stop the next nightly run too, so look for it the same day.

- **`sync_kitchen`** is the same step as in the nightly run.
- **`freshness_kitchen`** checks `kitchen` alone, in the same way as `source_freshness`. `fct_orders` still holds the load before.
- **`build_orders`** builds the kitchen staging models and `fct_orders` and no aggregate. If a model or a test before `fct_orders` failed, that table still holds the load before. If a test on `fct_orders` failed, the table already holds the new orders and readers see them. Read the log as for `dbt_build`.
- **`report_mode`** fails when `REPORT_MODE` is not `send`. The orders are built, but the nightly report reaches nobody. This DAG runs only after the cutover, when the target has to send the report. Set `REPORT_MODE` to `send` as in [Change a setting of the target](../migration/cutover.md#change-a-setting-of-the-target). The next load then succeeds, so there is nothing to clear. If the report of last night is missing, clear `daily_report` of that run without `--downstream`. After a rollback this DAG has to be paused.

### maintenance

The five tasks do not stop each other, so the run counts as a success when `disk_check`, the last one, succeeds, even after a `task-failed` message. The next night then posts no `recovered` message. One comes when you clear the failed task and the run succeeds again, or on the night after a run that failed as a whole, because `disk_check` failed or the run passed its timeout.

The run of 03:00 on 2 December has the logical date `2026-12-02T03:00:00+07:00`. This clears one task of it and nothing after it:

```bash
airflow tasks clear maintenance --task-regex '^db_clean$' --start-date 2026-12-02T03:00:00+07:00 --end-date 2026-12-02T03:00:00+07:00
```

- **`db_clean`, `log_clean` and `landing_clean`** delete Airflow's history after 30 days, task logs after 5 days and landing snapshots after 30 days. The log says what could not be deleted. The age is counted from the moment the task runs, so the next night deletes what was left and one failure needs no rerun. If the same task fails again the next night, find the cause, because the disk fills up.
- **`metadata_dump`** leaves no backup of that night when it fails or when a timeout skips it, so rerun it. The file gets the as-of of the run as its name, on whatever day you rerun it, and holds the database as it is then. Do not clear a dump that succeeded: the rerun would replace the old backup.
- **`disk_check`** says how full the disk is. Look for what grew in the folders of the stack and in `docker system df` on the machine, because Airflow stops when the disk is full.

### The clone and the simulators

- **`simulator_day` and `simulator_intraday`** play the client's business and are no part of the platform. Both have the task `generate`, and `simulator_day` runs `source_schema` before it. `sources hold data through ...` from `simulator_intraday` means one of two things. If the date in the message is the day of the run or later, that day is complete and nothing has to be done. If it is more than one day before, `simulator_day` did not write the day in between: clear that task first, then this one.
- **`source_schema`** fails when the source database differs from the files of `supabase/migrations/` in the image. It compares the columns and their types, row level security and the policies of the schemas `kitchen` and `story`. The log has one line per difference, such as `column kitchen.orders.status: in the migrations, not in the database`. The step only reads, so a rerun alone fails again, and `generate` runs after it whatever it says. `in the database, in no migration` after a migration was merged means that the deploy of that commit is not approved yet: the image holds the older files, and the message stops with the deploy. Any other line means that the database was changed outside a pull request. Keep the lines and decide with the owner of the source: either a new migration makes the files say the same, or the change is undone by hand. Do not run `supabase migration repair`.
- **`refresh_test_clone`** has one task, `clone`. It replaces `ANALYTICS_TEST` first and `RAW_TEST` second, and then lets the loader into `RAW_TEST`. A clone that fails leaves its database as it was, so after a failure `ANALYTICS_TEST` can be a day newer than `RAW_TEST` until the rerun. If the grant failed, `load_raw` fails on the test stack until the rerun.

## run-failed

The run failed and no task did. The message says why: the run passed its timeout, which is 6 hours for `platform_daily` and 2 hours for every other DAG, or no task could be scheduled. It can also say that somebody marked the run as failed. A reason in Airflow's own words is one this repo has no sentence for.

See which tasks finished:

```bash
airflow tasks states-for-dag-run platform_daily 2026-12-02T00:30:00+07:00
```

After a timeout Airflow marks every unfinished task as `skipped`, the one that was running too. Look for the skipped task that has a start date, open its log and find out why it was slow. When no task could be scheduled, look at the tasks before the first one that has no state. Then clear that task and everything after it with the command under `task-failed`. Rerun at once only if the cause is outside the platform, such as a warehouse that did not answer.

## recovered

The run succeeded and the run of the date before it stands as failed, or somebody cleared the run and it ran again. The earlier alarm is closed and there is nothing to run.

A backfill that runs a finished date again counts as a rerun, so a long backfill posts one message per date.

A recovery after a failed run does not repeat the failed date. Check that no date is left:

```bash
airflow dags list-runs platform_daily --state failed
```

Run each date that is still listed as described under `missed-run`.

## raw-columns

`*Raw columns, <date>*` lists the columns of the raw tables that the dbt sources do not declare, one line each. No task failed and the run went on: staging ignores such a column until it is declared, so no number changes. There is nothing to rerun.

To use the column, declare it in `dbt/models/bronze/_bronze__sources.yml`, add it to the staging model and build a new image. Until it is declared, the message comes with every nightly run. When a declared column is missing on the same night, `schema_notice` fails instead, and the new columns are only in its log.

## A deploy failed

No message goes to Slack. GitHub shows the job `production` of the workflow `deploy` as failed, and its log holds one line that starts with `DEPLOY FAILED`. Read the cause on the machine, from the checkout:

```bash
less ops/deploy/logs/<commit>.log
```

- **`a DAG run is active`**: nothing was changed. The log names the runs. Start the failed job again when they have ended.
- **`the database of the stack does not answer`** or **`has no line AIRFLOW_IMAGE`**: nothing was changed. Start the stack or repair `ops/compose/.env`, then start the job again.
- **`no image for <commit>`**: nothing reached the machine. Look at the jobs `dag_check` and `image` of the workflow `ci` for that commit.
- **`at step N; rolled back to <commit>`**: production runs the commit from before. The steps are listed in [Deploy](architecture.md#deploy). Repair the cause with a new pull request, or start the job again when the cause lay outside the platform.
- **`the rollback to <commit> failed too`**: production may be down, or the stack runs and the old semantic view could not be created. The end of the log says which part of the rollback failed.
- **`Azure did not run the command on the machine`**: nothing reached the machine. The job log hides the message of Azure, because it can name a resource. Run the same `az vm run-command invoke` from a shell that is signed in to read it.
- **`the machine gave no result`**: the script was cut off or did not start. If there is no log, the user or the path of the checkout in the repository secrets is wrong. If there is one, its last line shows how far the script came.

## missed-run

Healthchecks did not get the ping that ends a good run. If a `task-failed` or `run-failed` message came first, follow that one: a run that stops never reaches the ping. If no message came, the run did not start, Airflow is down or a task was killed. Check the scheduler, then the runs that failed:

```bash
airflow jobs check --job-type SchedulerJob
airflow dags list-runs platform_daily --state failed
```

Start Airflow again if the first command fails, or if the container is not running and you cannot open the shell. The newest missed night then starts by itself. The nights before it do not, so they have to be asked for.

### Run the missed dates

Wait until the newest night has finished. While it runs, this lists it:

```bash
airflow dags list-runs platform_daily --state running
```

A backfill leaves out a date that is still running, and it runs older dates beside it. Start the backfill early enough to finish before the next 00:30 for the same reason.

In the daytime, pause `orders_intraday` before a rerun or a backfill. Both DAGs write the folder `dbt/target` and the table `fct_orders`, so they must not run at the same time. Pause it when the first command lists no run, because a DAG that is paused in the middle of a run starts none of its later tasks:

```bash
airflow dags list-runs orders_intraday --state running
airflow dags pause orders_intraday
```

Unpause it when the rerun or the backfill has finished. If a load was due in between, the newest one starts at once:

```bash
airflow dags unpause orders_intraday
```

Before the cutover and after a rollback `orders_intraday` is paused already. Leave it so.

Print the logical dates of the first missed as-of and the newest one:

```bash
/opt/pipeline/bin/python /opt/airflow/dags/platform_dates.py 2026-12-01 2026-12-03
```

Pass the first and the last line to the backfill. Try it with `--dry-run` first, which only prints the dates:

```bash
airflow backfill create --dag-id platform_daily --from-date 2026-12-02T00:30:00+07:00 --to-date 2026-12-04T00:30:00+07:00 --max-active-runs 1 --reprocess-behavior completed
```

Keep `--max-active-runs 1`, because a backfill does not follow the limit set on the DAG. Let the range end at the newest night, even though that night has run: some tables show the state on the as-of, so the newest date has to be built last. `completed` runs the dates that already have a run again. While `parity` is in the chain, a date it has already measured fails there. Each date sends its own report, unless the ledger says it was sent.

### A public feed had no reading at 00:30

Fetch it later in the day. The feeds are `holidays`, `weather`, `fx`, `oil` and `gold`:

```bash
cd /opt/platform && /opt/pipeline/bin/python ingestion/fetch_market.py --feed weather --as-of 2026-12-01
```

The snapshot is written once. A second run prints `weather: already has a snapshot for 2026-12-01` and changes nothing.

### A snapshot written late has to reach raw

Load the public feeds for that date:

```bash
cd /opt/platform && /opt/pipeline/bin/python ingestion/load_raw.py --source market --as-of 2026-12-01
```

The next nightly run rebuilds the last three days and picks the rows up. For an older day, run the dates from that day to the newest night as above.

## Failures that send no message

These failures raise no error where they happen. The second column names what finds them.

| What goes wrong | Detector | Where you see it |
|---|---|---|
| The nightly run never starts | `ping` does not run | Healthchecks sends the missed-run alarm |
| The process of a nightly task is killed | `ping` does not run | Healthchecks sends the missed-run alarm. The exception is `fetch_market`: the run goes on without it, and `ping` still runs. A task killed in another DAG, such as `orders_intraday`, is reported by nobody |
| The kitchen database sends no new orders or deliveries | `source_freshness` when the newest row arrived more than 36 hours ago, `no_missing_day` when a day has no order | The task `source_freshness` or `dbt_build` fails and sends `task-failed`. The table of kitchens has no freshness check, because it changes only when a kitchen opens or closes |
| A table of the source database is changed by hand, or a deploy skips a table that exists with other columns | `source_schema` compares the database with the migration files each day | Its `task-failed` message, and the log lists each difference |
| A wallet or app file of a day is missing | `load_raw` fails on the missing file | Its `task-failed` message, and the log names the file |
| The ops sheet has no targets for a new month | `assert_open_kitchens_have_a_target` when a kitchen that was open on the first day of the month has orders | The task `dbt_build` fails and sends `task-failed` |
| The ops sheet gets no new weekly rating | `assert_ops_rating_is_recent` when the newest week in the sheet ended 14 days or more before the as-of. The rating covers four weeks and gets a new row each week. One missed week passes and the second does not, because a failed test holds back the report | The task `dbt_build` fails and sends `task-failed` |
| `REPORT_MODE` is still `dry-run` after the cutover, so the report step succeeds and sends nothing | `report_mode`, the last step of the intraday load in production | Its `task-failed` message after each load, the first one right after the switch. The [runbook](../migration/cutover.md#switch) unpauses `orders_intraday` at the switch and pauses it at a rollback, so the step runs only while the target has to send the report |
| A day has less than half the usual rows of its source: orders, deliveries, wallet transactions or app events | `assert_recent_loads_are_complete` compares the as-of day and the three days before it with the same weekday of the four weeks before | A warning in the log of `dbt_build`, which succeeds. No message is sent. The agent names the day in every answer that covers it |
| A public feed brings no new rows for more than 36 hours | `source_freshness` gives a warning | Only the log of that task, which succeeds. No message is sent |
| A public feed has no reading and the run goes on | `fetch_market` fails | Its own `task-failed` message. The step is off until the flag `MARKET_FEEDS` in `platform_tasks.py` is on |
| A semantic view, the glossary or the manifest in the repo is older than the knowledge base | `tools/gate.py` generates them again and compares | The round `gate` in CI |
| A knowledge base page names a column that the model no longer has | `tools/ground.py` compares the columns listed on the metric and table pages with the dbt contract | The round `ground` in CI |
| A golden case expects a wrong number | `golden_eval` recomputes the answer from silver with a second query | The task fails and sends `task-failed`. A mistake that both queries share is not found |

`source_freshness` does not notice an old ops sheet, because `fetch_ops` copies the sheet again each night and `load_raw` stamps the copy with the time of the load. `report_mode` notices nothing while `orders_intraday` is paused.

Nothing detects a day that lost fewer than half of its rows, or a short day in the first weeks of a source, when there is no usual count yet. `source_freshness` and `no_missing_day` pass as soon as the day has one row, and no step compares the number of rows with the source.

Nothing detects a wrong amount at the source that still looks plausible. Gold and the recompute from silver both read it, so they agree.

Nothing stops a reader of the dashboard or of the SQL tool from reading a gold table before its tests have passed. dbt tests a table after it has written it, and when a test fails, the wrong rows stay readable until the repair. Only the daily report waits for the tests.

Nothing detects a wrong answer of the agent to a question outside the golden cases. Only the person who reads it can find it, because no expected answer exists.
