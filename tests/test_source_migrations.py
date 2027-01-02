import re

import pytest
from conftest import MIGRATIONS, apply_migrations

COMMENT = re.compile(r"--[^\n]*|/\*.*?\*/", re.S)
BREAKS = {
    "drops a table or a column": re.compile(
        r"\bdrop\s+(table|schema|column)\b|\balter\s+table\b[^;]*\bdrop\s+(?!constraint\b|not\b|default\b|identity\b|expression\b)", re.I),
    "renames a table or a column": re.compile(r"\balter\s+(table|schema)\b[^;]*\b(rename\b(?!\s+constraint\b)|set\s+schema\b)", re.I),
    "changes a column type": re.compile(r"\balter\s+(column\s+)?[\w\"]+\s+(set\s+data\s+)?type\b", re.I),
}


def breaks(sql):
    code = COMMENT.sub(" ", sql)
    return [f"{what}; Fivetran, the loaders and the staging models read columns by name and the one-time history tables cannot follow, so add a column instead"
            for what, pattern in BREAKS.items() if pattern.search(code)]


def columns(conn):
    return conn.execute("select table_schema, table_name, column_name, data_type from information_schema.columns "
                        "where table_schema in ('kitchen', 'story') order by table_schema, table_name, ordinal_position").fetchall()


def test_the_migrations_build_an_empty_database_and_a_second_run_changes_nothing(empty_pg):
    assert columns(empty_pg) == []
    apply_migrations(empty_pg)
    first = columns(empty_pg)
    assert first
    apply_migrations(empty_pg)
    assert columns(empty_pg) == first


def test_every_file_is_a_migration_with_a_timestamp_of_its_own():
    names = [path.name for path in MIGRATIONS]
    assert names and [name for name in names if not re.fullmatch(r"\d{14}_[a-z0-9_]+\.sql", name)] == []
    timestamps = [name[:14] for name in names]
    assert timestamps == sorted(set(timestamps))


def test_no_migration_breaks_a_reader_of_the_source():
    problems = [f"{path.name} {problem}" for path in MIGRATIONS for problem in breaks(path.read_text(encoding="utf-8"))]
    assert not problems, "\n".join(problems)


@pytest.mark.parametrize("statement, what", [
    ("drop table if exists kitchen.deliveries;", "drops a table or a column"),
    ("alter table kitchen.orders drop column if exists discount;", "drops a table or a column"),
    ("alter table kitchen.orders drop discount;", "drops a table or a column"),
    ("alter table kitchen.orders rename to tickets;", "renames a table or a column"),
    ("ALTER TABLE kitchen.orders\n    RENAME COLUMN status TO state;", "renames a table or a column"),
    ("alter table kitchen.orders alter column discount type text;", "changes a column type"),
    ("alter table kitchen.orders alter discount set data type text;", "changes a column type"),
])
def test_a_statement_that_breaks_a_reader_is_refused(statement, what):
    [problem] = breaks(statement)
    assert problem.startswith(what) and "Fivetran" in problem


@pytest.mark.parametrize("statement", [
    "alter table kitchen.orders add column if not exists type text;",
    "alter table kitchen.orders alter column status drop not null;",
    "drop policy if exists anon_reads_kitchens on kitchen.kitchens;",
    "-- drop table kitchen.orders would stop the sync\ncreate table if not exists kitchen.refunds (order_id text);",
])
def test_a_statement_that_keeps_every_reader_working_is_accepted(statement):
    assert breaks(statement) == []
