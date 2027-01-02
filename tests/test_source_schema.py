import os
from types import SimpleNamespace

import psycopg
import pytest

import source_schema
from conftest import MIGRATIONS, apply_migrations
from source_schema import actual, differences, expected


def test_a_fact_is_missing_extra_or_different():
    migrations = {"column kitchen.orders.status": "text", "column kitchen.orders.subtotal": "numeric(18,2)", "row level security on kitchen.orders": "on"}
    database = {"column kitchen.orders.subtotal": "text", "row level security on kitchen.orders": "on", "policy anon_reads_orders on kitchen.orders": "exists"}
    assert differences(migrations, database) == [
        "column kitchen.orders.status: in the migrations, not in the database",
        "column kitchen.orders.subtotal: text in the database, numeric(18,2) in the migrations",
        "policy anon_reads_orders on kitchen.orders: in the database, in no migration"]
    assert differences(migrations, dict(migrations)) == []


def test_the_migrations_give_each_column_its_type_and_each_table_its_protection():
    facts = expected(MIGRATIONS)
    assert facts["column kitchen.orders.subtotal"] == "numeric(18,2)"
    assert facts["column kitchen.orders.ordered_at"] == "timestamp with time zone"
    assert facts["column story.state.id"] == "smallint" and facts["column story.state.updated_at"] == "timestamp with time zone"
    assert {fact for fact in facts if not fact.startswith("column ")} == {
        "row level security on kitchen.kitchens", "row level security on kitchen.orders", "row level security on kitchen.deliveries",
        "policy anon_reads_kitchens on kitchen.kitchens"}


def test_a_column_that_a_later_migration_adds_has_its_type(tmp_path):
    later = tmp_path / "later.sql"
    later.write_text("alter table kitchen.orders\n    add column if not exists probe_amount numeric(18, 2),\n    add column if not exists probe_flag boolean not null default true;\n")
    facts = expected([*MIGRATIONS, later])
    assert set(facts) - set(expected(MIGRATIONS)) == {"column kitchen.orders.probe_amount", "column kitchen.orders.probe_flag"}
    assert (facts["column kitchen.orders.probe_amount"], facts["column kitchen.orders.probe_flag"]) == ("numeric(18,2)", "boolean")


@pytest.fixture
def database(monkeypatch):
    facts, connections = expected(MIGRATIONS), []

    def connect(dsn):
        connections.append(SimpleNamespace(dsn=dsn, read_only=False))
        return connections[-1]

    monkeypatch.setattr(psycopg, "connect", connect)
    monkeypatch.setattr(source_schema, "actual", lambda conn: facts)
    monkeypatch.setenv("PLATFORM_PG_DSN", "postgresql://stand-in")
    return facts, connections


def test_a_database_that_matches_passes_and_is_read_on_a_read_only_connection(database, capsys):
    assert source_schema.main(["--as-of", "2026-12-01"]) == 0
    [conn] = database[1]
    assert (conn.dsn, conn.read_only) == ("postgresql://stand-in", True)
    assert capsys.readouterr().out == f"source schema for 2026-12-01: {len(database[0])} facts in the migrations, 0 differences\n"


def test_a_difference_fails_the_step_and_is_printed(database, capsys):
    del database[0]["row level security on kitchen.orders"]
    assert source_schema.main(["--as-of", "2026-12-01"]) == 1
    assert "  - row level security on kitchen.orders: in the migrations, not in the database\n" in capsys.readouterr().out


def test_the_structure_read_from_the_migrations_is_the_one_postgres_creates(pg):
    facts = expected(MIGRATIONS)
    assert differences(facts, actual(pg)) == [] and len(facts) == 25


@pytest.mark.parametrize("by_hand, difference", [
    ("alter table kitchen.orders drop column status", "column kitchen.orders.status: in the migrations, not in the database"),
    ("alter table kitchen.orders add column tip_amount numeric(18, 2)", "column kitchen.orders.tip_amount: in the database, in no migration"),
    ("alter table kitchen.orders alter column subtotal type text", "column kitchen.orders.subtotal: text in the database, numeric(18,2) in the migrations"),
    ("alter table kitchen.orders disable row level security", "row level security on kitchen.orders: in the migrations, not in the database"),
    ("create policy anon_reads_orders on kitchen.orders for select to anon using (true)", "policy anon_reads_orders on kitchen.orders: in the database, in no migration"),
    ("create table kitchen.scratch (note text)", "column kitchen.scratch.note: in the database, in no migration"),
])
def test_a_change_made_by_hand_is_one_difference(pg, by_hand, difference):
    pg.execute(by_hand)
    assert differences(expected(MIGRATIONS), actual(pg)) == [difference]


def test_a_table_made_by_hand_survives_the_migrations_and_is_found(empty_pg):
    empty_pg.execute("create schema kitchen")
    empty_pg.execute("create table kitchen.kitchens (kitchen_id text primary key, zone text)")
    apply_migrations(empty_pg)
    assert differences(expected(MIGRATIONS), actual(empty_pg)) == [
        "column kitchen.kitchens.city_zone: in the migrations, not in the database",
        "column kitchen.kitchens.opened_on: in the migrations, not in the database",
        "column kitchen.kitchens.zone: in the database, in no migration"]


def test_the_connection_of_the_check_refuses_a_write(monkeypatch, capsys):
    dsn = os.environ.get("PLATFORM_TEST_PG_DSN")
    if not dsn:
        pytest.skip("PLATFORM_TEST_PG_DSN is unset")
    connections, connect = [], psycopg.connect
    monkeypatch.setattr(psycopg, "connect", lambda dsn: connections.append(connect(dsn)) or connections[-1])
    monkeypatch.setenv("PLATFORM_PG_DSN", dsn)
    source_schema.main(["--as-of", "2026-12-01"])
    [conn] = connections
    conn.rollback()
    with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
        conn.execute("create schema probe")
    conn.close()
