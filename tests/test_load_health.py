from types import SimpleNamespace

import duckdb
import pytest
import yaml
from jinja2 import Environment
from kb import ROOT

FOLDER = ROOT / "dbt/models/gold/data_health"
DBT = SimpleNamespace(dateadd=lambda part, number, day: f"cast({day} + interval ({number}) {part} as date)")
INPUTS = {
    "dim_date": "date_day date, is_holiday boolean",
    "stg_kitchen__orders": "order_date date",
    "stg_kitchen__deliveries": "delivered_at timestamptz",
    "stg_wallet__transactions": "txn_date date",
    "stg_app__events": "event_date date",
}
UNIT_TESTS = yaml.safe_load((FOLDER / "_data_health__unit_tests.yml").read_text(encoding="utf-8"))["unit_tests"]
[MODEL] = yaml.safe_load((FOLDER / "_data_health__models.yml").read_text(encoding="utf-8"))["models"]


def rendered(path, variables, incremental=False):
    return Environment().from_string(path.read_text(encoding="utf-8")).render(
        config=lambda **options: "", ref=lambda model: model, var=variables.get, dbt=DBT, is_incremental=lambda: incremental,
        as_of=lambda: f"date '{variables['as_of']}'", local_date=lambda column: f"cast(timezone('Asia/Ho_Chi_Minh', {column}) as date)")


def built(given, variables, incremental=False):
    db = duckdb.connect()
    db.execute("set timezone = 'UTC'")
    for name, columns in INPUTS.items():
        db.execute(f"create table {name} ({columns})")
        names = [column.split()[0] for column in columns.split(", ")]
        for row in given.get(name, []):
            db.execute(f"insert into {name} values ({', '.join('?' for _ in names)})", [row.get(column) for column in names])
    db.execute(f"create table agg_load_health_daily as {rendered(FOLDER / 'agg_load_health_daily.sql', variables, incremental)}")
    return db


def records(db, sql):
    return db.execute(sql).fetch_arrow_table().to_pylist()


@pytest.mark.parametrize("case", UNIT_TESTS, ids=[case["name"] for case in UNIT_TESTS])
def test_the_unit_tests_of_the_model_hold_in_duckdb(case):
    given = {entry["input"].split("'")[1]: entry["rows"] for entry in case["given"] if entry["input"] != "this"}
    db = built(given, case["overrides"]["vars"], case["overrides"]["macros"]["is_incremental"])
    expected = case["expect"]["rows"]
    found = [{name: str(row[name]) if name in ("date_day", "first_day") else row[name] for name in expected[0]}
             for row in records(db, "select * from agg_load_health_daily")]
    in_order = lambda row: (row["load_source"], row["date_day"])
    assert sorted(found, key=in_order) == sorted(expected, key=in_order)


def test_the_model_writes_the_sources_and_columns_its_contract_names():
    day = "2026-12-01"
    db = built({"dim_date": [{"date_day": day, "is_holiday": False}], "stg_kitchen__orders": [{"order_date": day}],
                "stg_kitchen__deliveries": [{"delivered_at": f"{day} 05:00:00+00:00"}], "stg_wallet__transactions": [{"txn_date": day}],
                "stg_app__events": [{"event_date": day}]}, {"as_of": day, "short_load_share": 0.5})
    rows = records(db, "select * from agg_load_health_daily")
    columns = {column["name"]: column for column in MODEL["columns"]}
    [accepted] = [test["accepted_values"]["arguments"]["values"] for test in columns["load_source"]["data_tests"] if "accepted_values" in test]
    assert sorted(row["load_source"] for row in rows) == sorted(accepted)
    assert list(rows[0]) == list(columns)


@pytest.mark.parametrize("as_of, days", [("2026-12-10", ["2026-12-07", "2026-12-10"]), ("2026-12-14", [])])
def test_the_warning_lists_the_days_that_are_not_ok_inside_the_lookback(as_of, days):
    db = duckdb.connect()
    db.execute("create table agg_load_health_daily as select *, 1 as row_count, 3.0 as typical_row_count, false as is_holiday from (values "
               "(date '2026-12-06', 'app_events', 'short'), (date '2026-12-07', 'app_events', 'missing'), (date '2026-12-08', 'app_events', 'ok'), "
               "(date '2026-12-10', 'app_events', 'short'), (date '2026-12-15', 'app_events', 'short')) as health (date_day, load_source, load_status)")
    path = ROOT / "dbt/tests/assert_recent_loads_are_complete.sql"
    assert "severity='warn'" in path.read_text(encoding="utf-8")
    assert sorted(str(row[0]) for row in db.execute(rendered(path, {"as_of": as_of, "lookback_days": 3})).fetchall()) == days
