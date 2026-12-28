# Cutover runbook

The target DAGs, the parity runs, the result files, the dashboard and the MCP server are planned; this runbook applies once they exist.

The cutover moves readers from the legacy stack to the target. The legacy keeps building every night after the switch, so a rollback is the same switches in the other direction. Gold table names do not change, so a reader changes its connection, not its query. Write every step in the log below, with its time.

## Checks before the switch

1. The four gate files in `migration/results/`, `raw.json`, `one_to_one.json`, `layered.json` and `serving.json`, have zero open lines.
2. The domain that moves has 14 clean daily parity files in a row in `migration/results/daily/`.
3. No pull request is waiting to deploy.
4. Last night's backup of the Airflow database exists.
5. The rollback steps below are open.

## Switch

Switch in the quiet window: after both nightly runs have finished and before 10:45, when the first intraday load starts.

Kitchen operations moves first and savings second. A domain with a problem stays on the legacy while the other moves. The report is the only reader of each platform and it covers both domains, so in the demo both move in one window and the log records them as two lines.

1. Stop the legacy report: set the Airflow variable `legacy_report` on the legacy to `off`.
2. Start the target report: set `REPORT_MODE` to `send`.
3. Open the dashboard and the MCP server to their readers.
4. Unpause `orders_intraday` and `simulator_intraday`. Expect one failure alert from `simulator_intraday`: Airflow starts its overdue run of 19:45 the day before, and that day is already complete.

The legacy DAG stays on.

## Rollback

Roll back when the target fails twice for a reason the legacy does not have and no fix lands within two hours. The legacy stays as the fallback for seven clean days after the switch, with parity still running each night.

1. Pause the intraday DAGs on the target.
2. Stop the target report.
3. Turn the legacy report on again: set the Airflow variable `legacy_report` on the legacy to `send`.
4. Rebuild the last date on the legacy.
5. Measure the legacy gold again with `tools/parity.py --as-of <last date> --rerun`. The first file of that date is kept, and the legacy checksums in the new file are the same as before.
6. Write the rollback time in the log.

To switch forward again, turn the legacy report off, start the target report and the intraday DAGs, and write the second switch time in the log.

A rollback loses what exists only on the target: the target mart, the intraday numbers, the feeds and the agent.

## Log

| Time | What | Who | Result |
|---|---|---|---|
