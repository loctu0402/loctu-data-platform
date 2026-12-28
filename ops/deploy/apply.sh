#!/usr/bin/env bash
set -euo pipefail

commit=$1
cd "$(dirname "$0")/../compose"

in_scheduler() {
    docker compose exec -T -w /opt/platform airflow-scheduler "$@"
}

active_runs=$(bash ../deploy/active_runs.sh)
if [ -n "$active_runs" ]; then
    echo "$active_runs"
    echo "DEPLOY FAILED: a DAG run is active"
    exit 1
fi

git fetch origin
git merge --ff-only "$commit"
[ "$(git rev-parse HEAD)" = "$commit" ]

sed -i "s|^AIRFLOW_IMAGE=.*|AIRFLOW_IMAGE='$IMAGE_REPOSITORY:$commit'|" .env
docker compose pull
docker compose up -d --wait

in_scheduler airflow dags reserialize
in_scheduler airflow dags list-import-errors

as_of=$(in_scheduler /opt/pipeline/bin/python tools/latest_as_of.py)
in_scheduler bash -c "cd dbt && /opt/pipeline/bin/dbt build --target prod --profiles-dir . --vars '{as_of: $as_of}'"
in_scheduler /opt/pipeline/bin/python tools/check_semantic.py --as-of "$as_of"
in_scheduler /opt/pipeline/bin/python tools/check_access.py --via sql --target prod

echo "DEPLOYED $commit"
