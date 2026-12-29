from types import SimpleNamespace

import duckdb
import pytest
from jinja2 import Environment
from kb import ROOT

DBT = SimpleNamespace(date_trunc=lambda part, day: f"date_trunc('{part}', {day})",
                      dateadd=lambda part, number, day: f"({day} + interval ({number}) {part})")


def failing_rows(name, as_of, tables):
    sql = Environment().from_string((ROOT / "dbt" / "tests" / f"{name}.sql").read_text(encoding="utf-8")).render(
        ref=lambda model: model, as_of=lambda: f"date '{as_of}'", dbt=DBT)
    db = duckdb.connect()
    for table, query in tables.items():
        db.execute(f"create table {table} as {query}")
    return db.execute(sql).fetchall()


@pytest.mark.parametrize("target_month, kitchens", [("2026-12-01", []), ("2026-11-01", ["K01"])])
def test_a_month_without_a_target_row_fails_the_build(target_month, kitchens):
    rows = failing_rows("assert_open_kitchens_have_a_target", "2026-12-01", {
        "agg_kitchen_daily": "select date '2026-12-01' as date_day, 'K01' as kitchen_id, 'all' as platform, 120 as orders",
        "dim_kitchen": "select 'K01' as kitchen_id, date '2026-06-01' as opened_on",
        "agg_kitchen_target_monthly": f"select date '{target_month}' as month, 'K01' as kitchen_id",
    })
    assert [kitchen_id for _, kitchen_id, _ in rows] == kitchens


@pytest.mark.parametrize("as_of, failures", [("2026-12-06", 0), ("2026-12-19", 0), ("2026-12-20", 1), ("2026-11-29", 1)])
def test_a_rating_that_missed_two_weeks_fails_the_build(as_of, failures):
    ratings = {"stg_ops__trailing_4w_rating": "select date '2026-11-30' as week_start, 'K01' as kitchen_id"}
    assert len(failing_rows("assert_ops_rating_is_recent", as_of, ratings)) == failures
