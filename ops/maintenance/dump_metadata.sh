#!/usr/bin/env bash
set -euo pipefail

day=$1
url="https://$BACKUP_STORAGE_ACCOUNT.blob.core.windows.net/$BACKUP_CONTAINER/airflow-metadata/$day.sql.gz"
identity="http://169.254.169.254/metadata/identity/oauth2/token?api-version=2018-02-01&resource=https%3A%2F%2Fstorage.azure.com%2F"

dump=$(mktemp)
trap 'rm -f "$dump"' EXIT
PGPASSWORD=$AIRFLOW_DB_PASSWORD pg_dump --host postgres --username airflow --no-password airflow | gzip > "$dump"

token=$(curl --max-time 60 --fail --silent --show-error --header Metadata:true "$identity" \
    | python -c 'import json, sys; print(json.load(sys.stdin)["access_token"])')
curl --max-time 600 --fail --silent --show-error --upload-file "$dump" --header @- \
    --header "x-ms-version: 2019-12-12" --header "x-ms-blob-type: BlockBlob" "$url" <<< "Authorization: Bearer $token"
echo "uploaded $url"
