import re

import pandas as pd
import pytest
import requests

import schema_notice
import sf
from conftest import MIGRATIONS, ROOT
from kb import MANIFEST
from schema_notice import compare_columns

TABLE = re.compile(r"create table if not exists ([\w.]+) \((.*?)\n\);", re.S)
ALTER_TABLE = re.compile(r"alter table (?:if exists )?([\w.]+)\s(.*?);", re.S)
ADD_COLUMN = re.compile(r"add column (?:if not exists )?(\w+)")


def test_a_new_column_is_a_notice_and_a_missing_one_is_a_problem():
    declared = {"RAW.KITCHEN.ORDERS": {"ORDER_ID", "STATUS"}}
    actual = {"RAW.KITCHEN.ORDERS": {"ORDER_ID", "TIP_AMOUNT", "_FIVETRAN_SYNCED"}}
    notices, problems = compare_columns(declared, actual)
    assert notices == ["RAW.KITCHEN.ORDERS has a new column TIP_AMOUNT; staging ignores it until it is declared"]
    assert problems == ["RAW.KITCHEN.ORDERS lacks declared column STATUS"]


def test_a_table_missing_from_raw_lacks_each_declared_column():
    assert compare_columns({"RAW.APP.EVENTS": {"EVENT_ID", "USER_ID"}}, {}) == (
        [], ["RAW.APP.EVENTS lacks declared column EVENT_ID", "RAW.APP.EVENTS lacks declared column USER_ID"])


def raw_columns():
    source = "\n".join(path.read_text(encoding="utf-8") for path in MIGRATIONS).replace(" kitchen.", " RAW.KITCHEN.")
    scripts = source + (ROOT / "snowflake/setup/06_raw_tables.sql").read_text(encoding="utf-8")
    columns = {name.upper(): {line.split()[0].upper() for line in body.strip().splitlines()} for name, body in TABLE.findall(scripts)}
    for name, change in ALTER_TABLE.findall(scripts):
        columns[name.upper()] |= {column.upper() for column in ADD_COLUMN.findall(change)}
    return {name: names for name, names in columns.items() if name.startswith("RAW.")}


def test_the_columns_read_from_the_migrations_are_the_ones_postgres_creates(pg):
    created = {}
    for table, column in pg.execute("select table_name, column_name from information_schema.columns where table_schema = 'kitchen'"):
        created.setdefault(f"RAW.KITCHEN.{table.upper()}", set()).add(column.upper())
    assert created == {name: names for name, names in raw_columns().items() if name.startswith("RAW.KITCHEN.")}


def test_a_column_that_a_later_migration_adds_is_read(tmp_path, monkeypatch):
    later = tmp_path / "later.sql"
    later.write_text("alter table kitchen.orders\n    add column if not exists probe_amount numeric(18, 2),\n    add column if not exists probe_note text;\n")
    before = raw_columns()["RAW.KITCHEN.ORDERS"]
    monkeypatch.setitem(globals(), "MIGRATIONS", [*MIGRATIONS, later])
    assert raw_columns()["RAW.KITCHEN.ORDERS"] - before == {"PROBE_AMOUNT", "PROBE_NOTE"}


@pytest.mark.skipif(not MANIFEST.exists(), reason="run make parse first")
def test_every_column_of_the_raw_tables_is_declared(monkeypatch):
    monkeypatch.delenv("KITCHEN_SCHEMA", raising=False)
    declared, actual = schema_notice.declared_columns("RAW"), raw_columns()
    assert set(declared) == set(actual) and len(actual) == 18
    assert compare_columns(declared, actual) == ([], [])


@pytest.mark.skipif(not MANIFEST.exists(), reason="run make parse first")
def test_the_names_of_the_database_and_the_kitchen_schema_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("KITCHEN_SCHEMA", "postgres_kitchen")
    declared = schema_notice.declared_columns("RAW_TEST")
    assert "RAW_TEST.POSTGRES_KITCHEN.ORDERS" in declared and "RAW_TEST.KITCHEN_HISTORY.ORDERS" in declared
    assert not [table for table in declared if not table.startswith("RAW_TEST.")]


@pytest.fixture
def raw(monkeypatch):
    rows, queries, posts = [("KITCHEN", "ORDERS", "ORDER_ID"), ("KITCHEN", "ORDERS", "TIP_AMOUNT")], [], []

    def frame(conn, sql):
        queries.append(sql)
        return pd.DataFrame(rows, columns=["table_schema", "table_name", "column_name"])

    def post(url, **options):
        posts.append((url, options["json"]["text"]))
        raise requests.ConnectionError(f"no route to {url}")

    monkeypatch.setattr(sf, "connect", lambda: None)
    monkeypatch.setattr(sf, "frame", frame)
    monkeypatch.setattr(requests, "post", post)
    monkeypatch.setattr(schema_notice, "declared_columns", lambda database: {f"{database}.KITCHEN.ORDERS": {"ORDER_ID"}})
    monkeypatch.setenv("RAW_DATABASE", "RAW_TEST")
    monkeypatch.setenv("SLACK_WEBHOOK_URL", "https://hooks.invalid/secret")
    return rows, queries, posts


def test_a_notice_goes_to_slack_on_prod_and_a_post_that_fails_changes_nothing(raw, monkeypatch, capsys):
    monkeypatch.setenv("PLATFORM_ENV", "prod")
    assert schema_notice.main(["--as-of", "2026-12-01"]) == 0
    [(url, text)] = raw[2]
    assert "2026-12-01" in text and "RAW_TEST.KITCHEN.ORDERS has a new column TIP_AMOUNT" in text
    assert len(raw[1]) == 1 and "from RAW_TEST.information_schema.columns" in raw[1][0]
    printed = capsys.readouterr().out
    assert "ConnectionError" in printed and url not in printed


def test_the_test_stack_prints_the_notice_and_posts_nothing(raw, monkeypatch, capsys):
    monkeypatch.setenv("PLATFORM_ENV", "test")
    assert schema_notice.main(["--as-of", "2026-12-01"]) == 0
    assert raw[2] == [] and "new column TIP_AMOUNT" in capsys.readouterr().out


def test_a_night_with_a_missing_column_prints_the_new_ones_and_posts_nothing(raw, monkeypatch, capsys):
    raw[0][0] = ("KITCHEN", "ORDERS", "ORDER_NUMBER")
    monkeypatch.setenv("PLATFORM_ENV", "prod")
    assert schema_notice.main(["--as-of", "2026-12-01"]) == 1
    printed = capsys.readouterr().out
    assert raw[2] == [] and "new column TIP_AMOUNT" in printed and "lacks declared column ORDER_ID" in printed


def test_a_missing_column_stops_the_run(raw, capsys):
    raw[0][0] = ("KITCHEN", "ORDERS", "ORDER_NUMBER")
    assert schema_notice.main(["--as-of", "2026-12-01"]) == 1
    assert "  - RAW_TEST.KITCHEN.ORDERS lacks declared column ORDER_ID" in capsys.readouterr().out
