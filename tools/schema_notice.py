import argparse
import json
import os
import sys
from datetime import date

import requests

import sf
from kb import MANIFEST


def compare_columns(declared, actual):
    notices, problems = [], []
    for table, columns in sorted(declared.items()):
        found = actual.get(table, set())
        notices += [f"{table} has a new column {column}; staging ignores it until it is declared"
                    for column in sorted(found - columns) if not column.startswith("_")]
        problems += [f"{table} lacks declared column {column}" for column in sorted(columns - found) if not column.startswith("_")]
    return notices, problems


def declared_columns(database):
    sources = json.loads(MANIFEST.read_text(encoding="utf-8"))["sources"].values()
    schemas = {"kitchen": os.environ.get("KITCHEN_SCHEMA") or "KITCHEN"}
    return {
        f"{database}.{schemas.get(source['source_name'], source['schema'])}.{source['identifier']}".upper():
            {column.upper() for column in source["columns"]}
        for source in sources
    }


def actual_columns(database):
    rows = sf.frame(sf.connect(), f"select table_schema, table_name, column_name from {database}.information_schema.columns")
    tables = database.upper() + "." + rows["table_schema"] + "." + rows["table_name"]
    return rows.groupby(tables)["column_name"].agg(set).to_dict()


def post(text):
    try:
        requests.post(os.environ.get("SLACK_WEBHOOK_URL"), json={"text": text}, timeout=10).raise_for_status()
    except requests.RequestException as error:
        status = getattr(error.response, "status_code", "none")
        print(f"the notice was not posted: {type(error).__name__}, status {status}")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Compare the columns of the raw tables with the ones the dbt sources declare.")
    parser.add_argument("--as-of", type=date.fromisoformat, required=True)
    args = parser.parse_args(argv)
    database = os.environ.get("RAW_DATABASE") or "RAW"
    declared = declared_columns(database)
    notices, problems = compare_columns(declared, actual_columns(database))
    for notice in notices:
        print(notice)
    for problem in problems:
        print(f"  - {problem}")
    if notices and not problems and os.environ.get("PLATFORM_ENV") == "prod":
        post(f"*Raw columns, {args.as_of}*\n" + "\n".join(notices))
    print(f"schema notice for {args.as_of}: {len(declared)} tables, {len(notices)} notices, {len(problems)} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
