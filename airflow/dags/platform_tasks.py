from dataclasses import dataclass

AS_OF = "{{ as_of(logical_date | default(none)) }}"
UNTIL = "{{ until(logical_date | default(none)) }}"
PYTHON = "cd /opt/platform && /opt/pipeline/bin/python"
DBT = "cd /opt/platform/dbt && /opt/pipeline/bin/dbt"
DBT_OPTIONS = f"--target prod --profiles-dir . --vars '{{as_of: {AS_OF}}}'"
SOURCE_PYTHON = 'cd /opt/platform && PLATFORM_PG_DSN="$(cat /opt/keys/platform_pg_dsn)" /opt/pipeline/bin/python'
GENERATE = f"{SOURCE_PYTHON} ingestion/generate.py --as-of {AS_OF}"

FLAGS = {"MARKET_FEEDS": False}
NO_AS_OF = {"ping", "db_clean", "log_clean", "landing_clean", "disk_check", "clone", "report_mode"}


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
        Step("ping", 'curl -fsS --max-time 60 "$HEALTHCHECK_URL"', prod_only=True),
    ],
    "orders_intraday": [
        Step("sync_kitchen", f"{PYTHON} ingestion/fivetran.py --as-of {AS_OF}", prod_only=True),
        Step("freshness_kitchen", f"{DBT} source freshness --select source:kitchen {DBT_OPTIONS}"),
        Step("build_orders", f"{DBT} build --select stg_kitchen__orders stg_kitchen__deliveries stg_kitchen__kitchens "
                             f"int_kitchen__orders_enriched fct_orders --indirect-selection buildable {DBT_OPTIONS}"),
        Step("report_mode", 'test "$REPORT_MODE" = send || { echo "REPORT_MODE is $REPORT_MODE: the daily report reaches nobody"; exit 1; }',
             retries=0, prod_only=True),
    ],
    "maintenance": [
        Step("db_clean", 'AIRFLOW__DATABASE__SQL_ALCHEMY_CONN="postgresql+psycopg2://airflow:$AIRFLOW_DB_PASSWORD@postgres/airflow" '
                         "airflow db clean --clean-before-timestamp \"$(date -u -d '30 days ago' '+%Y-%m-%dT%H:%M:%S+00:00')\" "
                         "--skip-archive --error-on-cleanup-failure --yes", soft=True),
        Step("log_clean", "find /opt/airflow/logs -type f -mtime +5 -delete", soft=True),
        Step("landing_clean", "find /opt/landing -type f -name 'as_of=*.json*' -mtime +30 -delete", soft=True),
        Step("metadata_dump", f"cd /opt/platform && bash ops/maintenance/dump_metadata.sh {AS_OF}", soft=True),
        Step("disk_check", f"{PYTHON} ops/maintenance/disk_check.py"),
    ],
    "refresh_test_clone": [
        Step("clone", f"{PYTHON} tools/clone_test.py"),
    ],
    "simulator_day": [
        Step("source_schema", f"{SOURCE_PYTHON} tools/source_schema.py --as-of {AS_OF}", soft=True),
        Step("generate", GENERATE),
    ],
    "simulator_intraday": [
        Step("generate", f"{GENERATE} --until {UNTIL}"),
    ],
}


def enabled(dag_id, environment):
    return environment == "prod" or dag_id in ("platform_daily", "orders_intraday")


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
