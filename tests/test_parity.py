from datetime import date

import duckdb
import pytest

import bq
import parity
import sf
from parity import by_domain, checksum_sql, collect, compare, keys_sql

ROW = {"layer": "one_to_one", "domain": "kitchen_ops", "legacy_table": "gold.agg_kitchen_daily", "target_model": "one_to_one__agg_kitchen_daily",
       "key": ["date_day", "kitchen_id"], "compared_columns": {"date_day": "distinct", "orders": "sum"}, "tolerance": 0.005}
AS_OF = date(2026, 12, 1)
ORDERS = {"domain": "kitchen_ops", "key": ["order_id"], "compared_columns": {"net_amount": "sum", "is_completed": "count_true"}}
RAW = {**ORDERS, "layer": "raw", "legacy_table": "bronze_kitchen.orders", "target_model": ["RAW.KITCHEN_HISTORY.ORDERS", "RAW.KITCHEN.ORDERS"]}
ONE_TO_ONE = {**ORDERS, "layer": "one_to_one", "legacy_table": "gold.fct_orders", "target_model": "one_to_one__fct_orders", "tolerance": 0.005}
LAYERED = {**ORDERS, "layer": "layered", "legacy_table": "one_to_one__fct_orders", "target_model": "fct_orders", "tolerance": 0}
SERVING = {"layer": "serving", "domain": "kitchen_ops", "reader": "semantic_view", "name": "net_revenue", "tolerance": 0.005,
           "legacy_sql": "select sum(net_amount) from gold.fct_orders where order_date = date '{as_of}'",
           "target_sql": "select sum(net_amount) as Net_Revenue from ANALYTICS.gold.fct_orders where order_date = date '{as_of}'"}
DASHBOARD = {**SERVING, "reader": "dashboard", "target_sql": SERVING["target_sql"].replace("sum(net_amount)", "sum(net_amount) + 10")}
NEW_METRIC = {**SERVING, "name": "revenue_vs_target", "legacy_sql": None,
              "known_differences": [{"reason": "The legacy has no targets."}]}
TARGET_ONLY = {"layer": "layered", "domain": "savings", "legacy_table": None, "target_model": "mart_targets"}


@pytest.fixture
def warehouses(monkeypatch):
    db, asked = duckdb.connect(), []
    for database in ("RAW", "ANALYTICS"):
        db.execute(f"attach ':memory:' as {database}")
    for schema in ("bronze_kitchen", "gold", "recheck", "RAW.KITCHEN_HISTORY", "RAW.KITCHEN", "ANALYTICS.one_to_one", "ANALYTICS.gold"):
        db.execute(f"create schema {schema}")
    for table, keys in {"bronze_kitchen.orders": "1, 2, 3", "RAW.KITCHEN_HISTORY.ORDERS": "1, 2", "RAW.KITCHEN.ORDERS": "2, 3"}.items():
        db.execute(f"create table {table} as select unnest([{keys}]) as order_id")
    for table, amount, completed in [("gold.fct_orders", 90, True), ("recheck.fct_orders", 80, True),
                                     ("ANALYTICS.one_to_one.one_to_one__fct_orders", 90, True), ("ANALYTICS.gold.fct_orders", 90, False)]:
        db.execute(f"create table {table} as select * from (values (1, date '2026-12-01', 10.00, true), "
                   f"(2, date '2026-12-01', {amount}.00, {completed})) as orders(order_id, order_date, net_amount, is_completed)")

    def frame(conn, sql):
        asked.append((conn, sql))
        return db.execute(sql).df()

    monkeypatch.setattr(bq, "connect", lambda: "bigquery")
    monkeypatch.setattr(sf, "connect", lambda role: role)
    monkeypatch.setattr(bq, "frame", frame)
    monkeypatch.setattr(sf, "frame", frame)
    monkeypatch.setattr(parity, "models", lambda: {"one_to_one__fct_orders": {"schema": "one_to_one"}, "fct_orders": {"schema": "gold"}})
    monkeypatch.setattr(parity, "load_config", lambda path: [RAW, ONE_TO_ONE, LAYERED, TARGET_ONLY])
    monkeypatch.setenv("DW_DATABASE", "ANALYTICS")
    parity.connection.cache_clear()
    parity.read_row.cache_clear()
    yield asked
    parity.connection.cache_clear()
    parity.read_row.cache_clear()


def test_checksum_sql_counts_rows_and_keys_and_measures_each_column():
    assert checksum_sql("gold.agg_kitchen_daily", ROW) == (
        "select count(*) as _rows, count(distinct concat(cast(date_day as string), '|', cast(kitchen_id as string))) as _keys, "
        "count(distinct cast(date_day as string)) as date_day, round(sum(orders), 4) as orders from gold.agg_kitchen_daily")
    assert "sum(case when is_completed then 1 else 0 end) as is_completed" in checksum_sql("gold.fct_orders", ONE_TO_ONE)


def test_the_raw_layer_counts_the_keys_of_history_and_fivetran_together():
    assert keys_sql(["RAW.KITCHEN_HISTORY.ORDERS", "RAW.KITCHEN.ORDERS"], "order_id") == (
        "with loaded_keys as (select order_id from RAW.KITCHEN_HISTORY.ORDERS union all select order_id from RAW.KITCHEN.ORDERS) "
        "select count(distinct order_id) as _keys from loaded_keys")


def test_compare_is_exact_on_counts_and_tolerant_on_sums():
    left = {"m": {"_rows": 10, "date_day": 3, "orders": 1000.0}}
    assert compare(left, left, 0.005) == []
    assert compare(left, {"m": {"_rows": 11, "date_day": 3, "orders": 1000.0}}, 0.005) == ["m._rows: 10 against 11"]
    assert compare(left, {"m": {"_rows": 10, "date_day": 3, "orders": 1004.0}}, 0.005) == []
    assert compare(left, {"m": {"_rows": 10, "date_day": 3, "orders": 1006.0}}, 0.005) == ["m.orders: 1000.0 against 1006.0"]
    assert compare(left, {"m": {"_rows": 10, "date_day": 3, "orders": 1000.5}}, 0) == ["m.orders: 1000.0 against 1000.5"]
    assert compare(left, {"m": {"_rows": 10, "date_day": 3, "orders": None}}, 0.005) == ["m.orders: 1000.0 against None"]
    assert compare({"m": {"_rows": 1000}}, {"m": {"_rows": 1001}}, 0.005) == ["m._rows: 1000 against 1001"]


def test_problems_are_grouped_by_domain():
    domains = {"fct_orders": "kitchen_ops", "fct_savings_daily": "savings"}
    assert by_domain(["fct_orders._rows: 10 against 11"], domains) == {"kitchen_ops": ["fct_orders._rows: 10 against 11"], "savings": []}
    assert by_domain(["bronze_app.events._keys: 1 against 2"], {"bronze_app.events": "savings"}) == {"savings": ["bronze_app.events._keys: 1 against 2"]}


def test_each_layer_reads_its_two_sides(warehouses):
    assert collect([RAW], AS_OF) == ({"bronze_kitchen.orders": {"_keys": 3}}, {"bronze_kitchen.orders": {"_keys": 3}})
    left, right = collect([ONE_TO_ONE, TARGET_ONLY], AS_OF)
    assert left == right == {"fct_orders": {"_rows": 2, "_keys": 2, "net_amount": 100.0, "is_completed": 2}}
    assert [type(value) for value in left["fct_orders"].values()] == [int, int, float, int]
    assert collect([SERVING], AS_OF) == ({"semantic_view.net_revenue": {"value": 100.0}}, {"semantic_view.net_revenue": {"value": 100.0}})
    assert [conn for conn, _ in warehouses] == ["bigquery", "PLATFORM_TRANSFORMER"] * 3


def test_a_layered_row_is_read_on_snowflake_and_nothing_is_read_twice(warehouses):
    collect([ONE_TO_ONE], AS_OF)
    left, right = collect([LAYERED], AS_OF)
    assert (left["fct_orders"]["is_completed"], right["fct_orders"]["is_completed"]) == (2, 1)
    assert [conn for conn, _ in warehouses] == ["bigquery", "PLATFORM_TRANSFORMER", "PLATFORM_TRANSFORMER"]


def test_a_known_difference_keeps_its_line_and_is_not_a_problem(warehouses, monkeypatch):
    found = parity.measure("layered", AS_OF)
    assert (found["tables"], found["problems"]) == (1, ["fct_orders.is_completed: 2 against 1"])
    assert found["domains"] == {"kitchen_ops": found["problems"]}
    known = {**LAYERED, "known_differences": [{"column": "is_completed", "reason": "The flag has a new rule."}]}
    monkeypatch.setattr(parity, "load_config", lambda path: [known])
    explained = parity.measure("layered", AS_OF)
    assert explained["problems"] == [] and explained["lines"] == found["lines"]
    assert {"table": "fct_orders", "measure": "is_completed", "left": 2, "right": 1} in explained["lines"]


def test_a_table_row_without_its_legacy_table_key_is_an_error(warehouses, monkeypatch):
    row = {key: value for key, value in ONE_TO_ONE.items() if key != "legacy_table"}
    with pytest.raises(KeyError, match="legacy_table"):
        collect([row], AS_OF)
    monkeypatch.setattr(parity, "load_config", lambda path: [row])
    with pytest.raises(KeyError, match="legacy_table"):
        parity.missing_models(["one_to_one"])


def test_a_layer_without_rows_measures_zero_tables(warehouses):
    assert parity.measure("serving", AS_OF) == {"tables": 0, "lines": [], "problems": [], "domains": {}, "target_only": {}}


def test_a_number_with_two_readers_is_compared_for_each_and_one_without_a_legacy_side_is_not(warehouses, monkeypatch, capsys):
    monkeypatch.setattr(parity, "load_config", lambda path: [DASHBOARD, SERVING, NEW_METRIC])
    found = parity.measure("serving", AS_OF)
    assert (found["tables"], found["problems"]) == (2, ["dashboard.net_revenue.value: 100.0 against 110.0"])
    assert found["domains"] == {"kitchen_ops": found["problems"]}
    assert found["target_only"] == {"semantic_view.revenue_vs_target": "The legacy has no targets."}
    parity.print_findings(found)
    assert "  - target only, not compared: semantic_view.revenue_vs_target. The legacy has no targets.\n" in capsys.readouterr().out


def test_the_recheck_compares_the_stored_table_with_its_rerun(warehouses, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(parity, "RESULTS", tmp_path)
    assert parity.main(["--recheck", "gold.fct_orders", "--as-of", "2026-12-01"]) == 1
    assert "gold.fct_orders.net_amount: 100.0 against 90.0" in capsys.readouterr().out
    assert [conn for conn, _ in warehouses] == ["bigquery", "bigquery"] and not list(tmp_path.iterdir())
