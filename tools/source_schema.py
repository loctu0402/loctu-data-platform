import argparse
import os
import re
import sys
from datetime import date

import psycopg

from kb import ROOT

MIGRATIONS = ROOT / "supabase" / "migrations"
SCHEMAS = ["kitchen", "story"]
TABLE = re.compile(r"create table if not exists ([\w.]+) \((.*?)\n\);", re.S)
ALTER_TABLE = re.compile(r"alter table (?:if exists )?([\w.]+)\s(.*?);", re.S)
ADD_COLUMN = re.compile(r"add column (?:if not exists )?(\w+) ((?:[^,(]|\([^)]*\))+)")
CONSTRAINT = re.compile(r"\s+(?:primary key|not null|default|check|references|unique)\b.*", re.S)
ROW_SECURITY = re.compile(r"alter table ([\w.]+) enable row level security")
POLICY = re.compile(r"create policy (\w+) on ([\w.]+)")
TYPE_NAMES = {"timestamptz": "timestamp with time zone"}


def type_name(text):
    name = CONSTRAINT.sub("", text.strip().rstrip(",")).lower().replace(", ", ",")
    return TYPE_NAMES.get(name, name)


def columns_in(script):
    columns = {}
    for table, body in TABLE.findall(script):
        columns[table] = dict(line.split(maxsplit=1) for line in body.strip().splitlines())
    for table, change in ALTER_TABLE.findall(script):
        columns[table].update(ADD_COLUMN.findall(change))
    return columns


def expected(paths):
    script = "\n".join(path.read_text(encoding="utf-8") for path in paths)
    facts = {f"column {table}.{column}": type_name(text) for table, columns in columns_in(script).items() for column, text in columns.items()}
    facts.update({f"row level security on {table}": "on" for table in ROW_SECURITY.findall(script)})
    facts.update({f"policy {policy} on {table}": "exists" for policy, table in POLICY.findall(script)})
    return facts


def actual(conn):
    columns = conn.execute(
        "select table_schema, table_name, column_name, "
        "case when data_type = 'numeric' and numeric_precision is not null "
        "then 'numeric(' || numeric_precision || ',' || numeric_scale || ')' else data_type end "
        "from information_schema.columns where table_schema = any(%s)", [SCHEMAS]).fetchall()
    secured = conn.execute("select schemaname, tablename from pg_tables where rowsecurity and schemaname = any(%s)", [SCHEMAS]).fetchall()
    policies = conn.execute("select schemaname, tablename, policyname from pg_policies where schemaname = any(%s)", [SCHEMAS]).fetchall()
    facts = {f"column {schema}.{table}.{column}": name for schema, table, column, name in columns}
    facts.update({f"row level security on {schema}.{table}": "on" for schema, table in secured})
    facts.update({f"policy {policy} on {schema}.{table}": "exists" for schema, table, policy in policies})
    return facts


def differences(migrations, database):
    found = []
    for fact in sorted(migrations.keys() | database.keys()):
        if fact not in database:
            found.append(f"{fact}: in the migrations, not in the database")
        elif fact not in migrations:
            found.append(f"{fact}: in the database, in no migration")
        elif migrations[fact] != database[fact]:
            found.append(f"{fact}: {database[fact]} in the database, {migrations[fact]} in the migrations")
    return found


def main(argv=None):
    parser = argparse.ArgumentParser(description="Compare the structure of the source database with the one the migration files give.")
    parser.add_argument("--as-of", type=date.fromisoformat, required=True)
    args = parser.parse_args(argv)
    migrations = expected(sorted(MIGRATIONS.iterdir()))
    conn = psycopg.connect(os.environ["PLATFORM_PG_DSN"])
    conn.read_only = True
    found = differences(migrations, actual(conn))
    for difference in found:
        print(f"  - {difference}")
    print(f"source schema for {args.as_of}: {len(migrations)} facts in the migrations, {len(found)} differences")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
