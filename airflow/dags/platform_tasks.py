from dataclasses import dataclass

AS_OF = "{{ as_of(logical_date | default(none)) }}"
PYTHON = "cd /opt/platform && /opt/pipeline/bin/python"
DBT = "cd /opt/platform/dbt && /opt/pipeline/bin/dbt"
DBT_OPTIONS = f"--target prod --profiles-dir . --vars '{{as_of: {AS_OF}}}'"

FLAGS = {"MARKET_FEEDS": False}
NO_AS_OF = {"maintenance", "refresh_test_clone"}


@dataclass(frozen=True)
class Step:
    task_id: str
    command: str
    retries: int = 2
    pool: str | None = None
    soft: bool = False
    flag: str | None = None
    prod_only: bool = False


CHAINS = {
    "platform_daily": [
        Step("fetch_ops", f"{PYTHON} ingestion/fetch_sheets.py --as-of {AS_OF}"),
        Step("fetch_market", f"{PYTHON} ingestion/fetch_market.py --feed all --as-of {AS_OF}",
             pool="public_api", soft=True, flag="MARKET_FEEDS"),
        Step("sync_kitchen", f"{PYTHON} ingestion/fivetran.py --as-of {AS_OF}", prod_only=True),
        Step("load_raw", f"{PYTHON} ingestion/load_raw.py --source all --as-of {AS_OF}"),
        Step("schema_notice", f"{PYTHON} tools/schema_notice.py --as-of {AS_OF}"),
        Step("source_freshness", f"{DBT} source freshness {DBT_OPTIONS}"),
        Step("dbt_build", f"{DBT} build {DBT_OPTIONS}"),
        Step("golden_eval", f"{PYTHON} tools/eval_golden.py --live --target prod --as-of {AS_OF}"),
        Step("daily_report", f"{PYTHON} report/daily_report.py --as-of {AS_OF}"),
        Step("parity", f"{PYTHON} tools/parity.py --as-of {AS_OF}", flag="SHADOW"),
        Step("ping", 'curl -fsS "$HEALTHCHECK_URL"', prod_only=True),
    ],
}


def steps_for(dag_id, environment, shadow):
    flags = {**FLAGS, "SHADOW": shadow == "on"}
    return [step for step in CHAINS[dag_id]
            if (step.flag is None or flags[step.flag]) and (environment == "prod" or not step.prod_only)]


def dependencies(steps):
    waits, upstream = {}, []
    for step in steps:
        if not any(before.soft for before in upstream):
            rule = "all_success"
        elif upstream[0].soft:
            rule = "all_done"
        else:
            rule = "all_done_min_one_success"
        waits[step.task_id] = ([before.task_id for before in upstream], rule)
        upstream = [*upstream, step] if step.soft else [step]
    return waits
