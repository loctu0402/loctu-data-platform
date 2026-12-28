#!/usr/bin/env bash
set -euo pipefail

docker compose -f "$(dirname "$0")/../compose/docker-compose.yml" exec -T postgres \
    psql --username airflow --dbname airflow --tuples-only --no-align \
    --command "select dag_id, run_id, state from dag_run where state in ('queued', 'running')"
