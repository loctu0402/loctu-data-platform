import argparse
import os
import sys
from datetime import date, datetime, timezone

from sources import FILE_TABLES, POSTGRES_TABLES, AsOfError, connect, read_files, read_frontier, read_table


def check_frontier(conn, as_of):
    frontier = read_frontier(conn)
    if frontier != as_of:
        raise AsOfError(f"sources hold data through {frontier}; legacy load for {as_of} would load other days")


def read_sources(conn, files_root):
    frames = {t: read_table(conn, t) for t in POSTGRES_TABLES}
    frames["kitchen.orders"] = frames["kitchen.orders"].drop(columns="customer_phone")
    return frames | {t: read_files(files_root, t) for t in FILE_TABLES}


def bronze_name(table):
    return f"bronze_{table}"


def load_bigquery(tables, project, location):
    from google.cloud import bigquery

    client = bigquery.Client(project=project, location=location)
    loaded_at = datetime.now(timezone.utc)
    for name, df in tables.items():
        dataset = name.split(".")[0]
        client.create_dataset(bigquery.Dataset(f"{project}.{dataset}"), exists_ok=True)
        job = client.load_table_from_dataframe(
            df.assign(_loaded_at=loaded_at),
            f"{project}.{name}",
            job_config=bigquery.LoadJobConfig(write_disposition="WRITE_TRUNCATE"),
        )
        job.result()
        print(f"{name:30s} {len(df):>9,d} rows")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Copy the source systems into BigQuery bronze.")
    parser.add_argument("--as-of", type=date.fromisoformat, required=True)
    parser.add_argument("--project", default=os.environ.get("GCP_PROJECT_ID"))
    parser.add_argument("--location", default="asia-southeast1")
    args = parser.parse_args(argv)
    try:
        with connect(os.environ["PLATFORM_PG_DSN"]) as conn:
            conn.read_only = True
            check_frontier(conn, args.as_of)
            frames = read_sources(conn, os.environ["PLATFORM_FILES_ROOT"])
    except AsOfError as error:
        print(error)
        return 2
    load_bigquery({bronze_name(t): frame for t, frame in frames.items()}, args.project, args.location)
    return 0


if __name__ == "__main__":
    sys.exit(main())
