from datetime import date
from types import SimpleNamespace

import duckdb
import pytest
import yaml
from jinja2 import Environment
from kb import ROOT

FOLDER = ROOT / "dbt/models/gold/ops"
DBT = SimpleNamespace(
    date_trunc=lambda part, day: f"cast(date_trunc('{part}', {day}) as date)",
    dateadd=lambda part, number, day: f"cast({day} + interval ({number}) {part} as date)")
UNIT_TESTS = [case for case in yaml.safe_load((FOLDER / "_ops__unit_tests.yml").read_text(encoding="utf-8"))["unit_tests"]
              if case["model"] == "dim_date"]


@pytest.mark.parametrize("case", UNIT_TESTS, ids=[case["name"] for case in UNIT_TESTS])
def test_the_unit_tests_of_the_model_hold_in_duckdb(case):
    db = duckdb.connect()
    db.execute("create table stg_market__holidays (holiday_date date, holiday_name varchar)")
    for row in case["given"][0]["rows"]:
        db.execute("insert into stg_market__holidays values (?, ?)", [row["holiday_date"], row["holiday_name"]])
    sql = Environment().from_string((FOLDER / "dim_date.sql").read_text(encoding="utf-8")).render(
        var=case["overrides"]["vars"].get, ref=lambda model: model, dbt=DBT, day_of_week=lambda day: f"isodow({day})")
    expected = case["expect"]["rows"]
    found = [{name: str(row[name]) if isinstance(row[name], date) else row[name] for name in expected[0]}
             for row in db.execute(sql).fetch_arrow_table().to_pylist()]
    assert sorted(found, key=lambda row: row["date_day"]) == expected


def test_the_paydays_are_the_days_the_wallet_story_uses():
    days = "in (1, 2, 3, 15, 16)"
    assert days in (FOLDER / "dim_date.sql").read_text(encoding="utf-8")
    assert days in (ROOT / "ingestion/generator.py").read_text(encoding="utf-8")
