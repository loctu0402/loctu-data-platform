#!/usr/bin/env bash
set -euo pipefail

branch=$1
option=${2:-}
cd "$(dirname "$0")/../.."
checkout="$PWD-test"
env_file="$PWD/ops/compose/test.env"

git fetch origin
commit=$(git rev-parse --verify "origin/$branch")
if [ -d "$checkout" ]; then
    git -C "$checkout" checkout --detach "$commit"
else
    git worktree add --detach "$checkout" "$commit"
fi

export AIRFLOW_IMAGE="$IMAGE_REPOSITORY:$commit" ENV_FILE_PATH="$env_file"
export PLATFORM_ENV=test DW_DATABASE=ANALYTICS_TEST RAW_DATABASE=RAW_TEST SHADOW=off REPORT_MODE=dry-run

stack() {
    docker compose -p airflow-test --env-file "$env_file" -f "$checkout/ops/compose/docker-compose.yml" "$@"
}

in_scheduler() {
    stack exec -T -w /opt/platform airflow-scheduler "$@"
}

stack down --volumes
if [ "$option" != --keep ]; then
    trap 'stack down --volumes' EXIT
fi
stack up -d --wait

as_of=$(in_scheduler /opt/pipeline/bin/python tools/latest_as_of.py)
logical_date=$(in_scheduler /opt/pipeline/bin/python /opt/airflow/dags/platform_dates.py "$as_of" "$as_of")
in_scheduler airflow dags reserialize
in_scheduler airflow dags trigger --logical-date "$logical_date" platform_daily
in_scheduler airflow dags unpause platform_daily

state=queued
while [ "$state" = queued ] || [ "$state" = running ]; do
    sleep 30
    state=$(in_scheduler airflow dags state platform_daily "$logical_date" | tail -n 1)
done

echo "TEST RUN $state for $as_of on $commit"
[ "$state" = success ]
