#!/usr/bin/env bash
set -euo pipefail

commit=$1
cd "$(dirname "$0")/../compose"

in_scheduler() {
    docker compose exec -T -w /opt/platform airflow-scheduler "$@"
}

set_image() {
    sed -i "s|^AIRFLOW_IMAGE=.*|$1|" .env
}

roll_back() {
    if git reset --keep "$previous_commit" && set_image "$previous_image" && docker compose up -d --wait \
        && { [ "$step" != 6 ] || in_scheduler /opt/pipeline/bin/python tools/apply_semantic.py; }; then
        echo "DEPLOY FAILED at step $step; rolled back to $previous_commit"
    else
        echo "DEPLOY FAILED at step $step; the rollback to $previous_commit failed too"
    fi
    exit 1
}

if ! active_runs=$(bash ../deploy/active_runs.sh); then
    echo "DEPLOY FAILED: the database of the stack does not answer, so nobody knows whether a DAG run is active"
    exit 1
fi
if [ -n "$active_runs" ]; then
    echo "$active_runs"
    echo "DEPLOY FAILED: a DAG run is active"
    exit 1
fi

previous_commit=$(git rev-parse HEAD)
if ! previous_image=$(grep '^AIRFLOW_IMAGE=' .env); then
    echo "DEPLOY FAILED: ops/compose/.env has no line AIRFLOW_IMAGE, so there is no image to go back to"
    exit 1
fi
step=3
trap roll_back EXIT

git fetch origin
git merge --ff-only "$commit"
[ "$(git rev-parse HEAD)" = "$commit" ]

step=4
set_image "AIRFLOW_IMAGE='$IMAGE_REPOSITORY:$commit'"
docker compose pull
docker compose up -d --wait

step=5
in_scheduler airflow dags reserialize
in_scheduler airflow dags list-import-errors

step=6
as_of=$(in_scheduler /opt/pipeline/bin/python tools/latest_as_of.py)
in_scheduler bash -c "cd dbt && /opt/pipeline/bin/dbt build --target prod --profiles-dir . --vars '{as_of: $as_of}'"
in_scheduler /opt/pipeline/bin/python tools/apply_semantic.py
in_scheduler /opt/pipeline/bin/python tools/check_semantic.py --as-of "$as_of"
in_scheduler /opt/pipeline/bin/python tools/check_access.py --via sql --target prod

trap - EXIT
echo "DEPLOYED $commit"
