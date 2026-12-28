import argparse
import os
import sys
import time
from datetime import date, datetime, timezone

import requests

CONNECTIONS = "https://api.fivetran.com/v1/connections"


class SyncTimeout(Exception):
    pass


class SyncFailed(Exception):
    pass


def trigger(connection_id, session):
    response = session.post(f"{CONNECTIONS}/{connection_id}/sync", json={"force": False}, timeout=30)
    response.raise_for_status()
    result = response.json()["data"]["result"]
    if result not in ("STARTED", "ALREADY_RUNNING"):
        raise RuntimeError(f"{connection_id} did not start a sync: {result}")


def wait(connection_id, since, session, timeout_s=1800, poll_s=30, sleep=time.sleep):
    deadline = time.monotonic() + timeout_s
    for _ in range(0, timeout_s, poll_s):
        left = deadline - time.monotonic()
        if left <= 0:
            break
        sleep(min(poll_s, left))
        response = session.get(f"{CONNECTIONS}/{connection_id}", timeout=30)
        response.raise_for_status()
        status = response.json()["data"]
        succeeded_at, failed_at = (status[name] and datetime.fromisoformat(status[name]) for name in ("succeeded_at", "failed_at"))
        if succeeded_at and succeeded_at > since:
            return succeeded_at
        if failed_at and failed_at > since:
            raise SyncFailed(f"the sync of {connection_id} failed at {failed_at}")
    raise SyncTimeout(f"no sync of {connection_id} succeeded after {since} within {timeout_s} s")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Start a Fivetran sync of the kitchen tables and wait until it has succeeded.")
    parser.add_argument("--as-of", type=date.fromisoformat, required=True)
    args = parser.parse_args(argv)
    connection_id = os.environ["FIVETRAN_CONNECTION_ID"]
    session = requests.Session()
    session.auth = (os.environ["FIVETRAN_API_KEY"], os.environ["FIVETRAN_API_SECRET"])
    session.headers["Accept"] = "application/json;version=2"
    since = datetime.now(timezone.utc)
    try:
        trigger(connection_id, session)
        synced_at = wait(connection_id, since, session)
    except requests.RequestException as error:
        status = getattr(error.response, "status_code", "none")
        print(f"Fivetran did not answer for {connection_id}: {type(error).__name__}, status {status}")
        return 1
    print(f"{connection_id} synced at {synced_at} for {args.as_of}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
