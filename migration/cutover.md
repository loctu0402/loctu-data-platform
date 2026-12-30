# Cutover runbook

The target DAGs with their parity step, the setup script of the MCP server and the specification of the dashboard are in this repo. None of them has been used: no task of a DAG has run, the Airflow stack has never been started, no gate and no day has been measured, the MCP server has not been created and the dashboard has not been built. This runbook applies once all of that has happened.

The cutover moves readers from the legacy stack to the target. The legacy keeps building every night after the switch, so a rollback is the same switches in the other direction. Gold table names do not change, so a reader changes its connection, not its query. Write every step in the log below, with its time.

## Checks before the switch

1. The four gate files in `migration/results/`, `raw.json`, `one_to_one.json`, `layered.json` and `serving.json`, have zero open lines.
2. The domain that moves has 14 clean daily parity files in a row in `migration/results/daily/`.
3. No pull request is waiting to deploy.
4. Last night's backup of the Airflow database exists.
5. The rollback steps below are open.

## Switch

Switch in the quiet window: after both nightly runs have finished and before 11:00, when the first intraday load, `orders_intraday`, starts. In this demo finish by 10:45, when `simulator_intraday` writes the orders for that load.

Kitchen operations moves first and savings second. A domain with a problem stays on the legacy while the other moves. The report is the only reader of each platform and it covers both domains, so in the demo both move in one window and the log records them as two lines.

1. Stop the legacy report: set the Airflow variable `legacy_report` on the legacy to `off`.
2. Start the target report: [change the setting](#change-a-setting-of-the-target) `REPORT_MODE` to `send`, and go on when the scheduler prints `send`. With the old value the report step succeeds without sending, and the step `report_mode` of `orders_intraday` fails at the first load after step 4.
3. Open the dashboard and the MCP server to their readers.
4. Unpause `orders_intraday` and `simulator_intraday`. Expect one failure alert from `simulator_intraday`: Airflow starts its overdue run of 19:45 the day before, and that day is already complete.

The legacy DAG stays on.

## Rollback

Roll back when the target fails twice for a reason the legacy does not have and no fix lands within two hours. The legacy stays as the fallback for seven clean days after the switch, with parity still running each night.

1. Pause the intraday DAGs on the target. `orders_intraday` would fail at each load once the report is in `dry-run`.
2. Stop the target report: [change the setting](#change-a-setting-of-the-target) `REPORT_MODE` to `dry-run`, and go on when the scheduler prints `dry-run`. With the old value both reports reach the readers.
3. Turn the legacy report on again: set the Airflow variable `legacy_report` on the legacy to `send`.
4. Rebuild the last date on the legacy.
5. Measure the legacy gold again with `tools/parity.py --as-of <last date> --rerun`, at the time named under [Measure a day again](#measure-a-day-again). The first file of that date is kept. The new file has no open lines, like the first, so every day of the legacy gold still equals the target.
6. Write the rollback time in the log.

To switch forward again, turn the legacy report off, start the target report as in step 2 of the switch, unpause the intraday DAGs, and write the second switch time in the log.

A rollback loses what exists only on the target: the target mart, the intraday numbers, the feeds and the agent.

## Change a setting of the target

`REPORT_MODE` and `SHADOW` come from the env file of the Compose stack, and a running container keeps the values it was started with. Change a setting when no run is active, because the containers are replaced and a running task stops with them.

1. Edit the line in `ops/compose/.env` on the machine.
2. Start the stack again, from the checkout:

   ```bash
   docker compose -f ops/compose/docker-compose.yml up -d
   ```
3. Read the value inside the scheduler. The setting is changed when this prints the new one:

   ```bash
   docker compose -f ops/compose/docker-compose.yml exec airflow-scheduler printenv REPORT_MODE
   ```

`SHADOW` is changed in the same way, and the last command then ends in `SHADOW`. It is `on` from the first of the 14 nights to the end of the seven days after the switch. Any other value leaves `parity` out of the nightly run. Before it goes to `on`, the image has to hold the gate files, as described in [The image and the stack](../docs/architecture.md#the-image-and-the-stack).

## Measure a day again

`tools/parity.py --rerun` compares whole tables as they stand at that moment. After the cutover each intraday load brings the orders of today into the raw kitchen tables and into `fct_orders`. The legacy and `one_to_one__fct_orders` do not have them.

The tool refuses a day the tables have moved past. It prints a line such as `day 2026-12-21 not measured: in layered, the target side holds data through 2026-12-22`, exits with code 2 and writes no file. The same happens to an older day once the next nightly run has built.

The raw layer has no such lock. A load that has brought orders into the raw tables and has not built `fct_orders` yet shows differences that are not real, and the new file then replaces the clean one when the clean days in a row are counted. So the time still matters.

Measure after both nightly runs have finished and before the first intraday load at 11:00, and only the as-of of those runs. If a load has already run today, do not measure. The `parity` step of the next nightly run compares the tables again, for its own date.

## Log

| Time | What | Who | Result |
|---|---|---|---|
