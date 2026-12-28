# Alerts: what each message means and what to do

Airflow sends three kinds of message: a task failed, a run failed without a failed task, and a run recovered. Healthchecks sends the fourth when the nightly run did not finish, because a stopped scheduler cannot report itself. Only the production stack sends messages. One plugin, `airflow/plugins/failure_alert.py`, sends the first three for every DAG. A failed task goes to Slack and email, the other two to Slack.

A run of the nightly DAG, of the intraday load and of the two simulators is for one business day, the as-of. The nightly run of 2 December at 00:30 in Vietnam has the logical date `2026-12-02T00:30:00+07:00` and the as-of `2026-12-01`. Run the commands below inside the Airflow container. They use these example dates, and none of them has run on an Airflow yet.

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

Some tasks need more than a rerun:

- **`fetch_market`** reads public feeds and is the only task of the nightly run that may fail without stopping it. A failed feed posts this message and the run goes on, while a failed ops sheet (`fetch_ops`) stops the run. The message names the step and not the feed. The log names the feed near its start, in a line such as `feed weather failed: ...`. The rows of that feed are missing for the day until you fetch it again, as described under `missed-run`. A line in the log of `fetch_ops` that starts with `tab` says what is wrong in the ops sheet, and once the sheet is fixed `fetch_sheets.py --as-of <date> --refetch` writes a new snapshot.
- **`load_raw`** stops when the files source has no partition for a day it has to load. The log ends with `FileNotFoundError` and the path of the missing file, such as `.../wallet/accounts/day=2026-12-01/part-0.parquet`. On the first load of an empty folder it reads `no wallet.accounts partition up to 2026-12-01 under <folder>`. The loader never skips a day on its own, because nobody would see the gap. Have the source write that day, then rerun the task. In this demo the generator is the source:

  ```bash
  cd /opt/platform && PLATFORM_PG_DSN="$(cat /opt/keys/platform_pg_dsn)" /opt/pipeline/bin/python ingestion/generate.py --as-of 2026-12-01
  ```

  It writes every day since the last one it wrote. It refuses a day older than that with `sources hold data through ...`, so it cannot write a file again that was deleted from an older day. The generator needs the credentials of the sources, which the nightly tasks do not use.
- **`daily_report`** keeps one file per as-of and channel in `PLATFORM_LEDGER_ROOT`, and a rerun sends only the channels without a file. That folder has to outlive the container. If it is lost, a rerun sends everything again.
- **`parity`** writes one file per day and refuses to write it twice. When the two sides differ, the first try writes the file and fails, and the next tries say that the file exists. Read the log of the first try. After a fix, measure the day again by hand. A rerun of the task would fail again:

  ```bash
  cd /opt/platform && /opt/pipeline/bin/python tools/parity.py --as-of 2026-12-01 --rerun
  ```
- **`simulator_day` and `simulator_intraday`** play the client's business and are no part of the platform. `sources hold data through ...` from `simulator_intraday` means one of two things. If the date in the message is the day of the run or later, that day is complete and nothing has to be done. If it is more than one day before, `simulator_day` did not write the day in between: clear that task first, then this one.
- **`maintenance`** has five tasks that do not stop each other, so its run counts as a success when `disk_check`, the last one, succeeds, even after one of these messages. The next night then posts no `recovered` message. One comes when you clear the failed task and the run succeeds again, or on the night after a run that failed as a whole, because `disk_check` failed or the run passed its timeout. `disk_check` says how full the disk is. Look for what grew in the folders of the stack and in `docker system df` on the machine, because Airflow stops when the disk is full. After a failed `metadata_dump` there is no backup of that night, so rerun it. The file gets the as-of of the run as its name, on whatever day you rerun it, and holds the database as it is then. Do not clear a dump that succeeded: the rerun would replace the old backup.
- **`refresh_test_clone`** replaces `ANALYTICS_TEST` first and `RAW_TEST` second. A statement that fails leaves its database as it was, so after a failure `ANALYTICS_TEST` can be a day newer than `RAW_TEST` until the rerun.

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

## missed-run

Healthchecks did not get the ping that ends a good run. If a `task-failed` or `run-failed` message came first, follow that one: a run that stops never reaches the ping. If no message came, the run did not start, Airflow is down or a task was killed. Check the scheduler, then the runs that failed:

```bash
airflow jobs check --job-type SchedulerJob
airflow dags list-runs platform_daily --state failed
```

Start Airflow again if the first command fails. The newest missed night then starts by itself. The nights before it do not, so they have to be asked for.

### Run the missed dates

Wait until the newest night has finished. While it runs, this lists it:

```bash
airflow dags list-runs platform_daily --state running
```

A backfill leaves out a date that is still running, and it runs older dates beside it. Start the backfill early enough to finish before the next 00:30 for the same reason.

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
