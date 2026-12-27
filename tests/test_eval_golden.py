import copy
import json
from datetime import date
from decimal import Decimal

import eval_golden
import pytest
import sf
import yaml
from eval_golden import case_problems, known_terms, matches, offline_checks
from kb import CASE_TEMPLATE, MANIFEST, area_names, load_area, load_cases, models

pytestmark = pytest.mark.skipif(not MANIFEST.exists(), reason="run make parse first")


@pytest.fixture
def ctx():
    answer, refusal = yaml.safe_load_all(CASE_TEMPLATE.read_text(encoding="utf-8"))
    areas = {n: load_area(n) for n in area_names()}
    return {"answer": answer, "refusal": refusal, "areas": areas, "models": models(), "terms": known_terms(areas.values())}


def check(ctx, cid, case):
    area = "savings" if cid.startswith("S") else "kitchen_ops"
    shape = ctx["refusal"] if case.get("expect_refusal") else ctx["answer"]
    return case_problems(f"evals/golden/{area}/{cid}.yaml", case, shape, area, ctx["areas"][area], ctx["models"], ctx["terms"])


def case(cid):
    area = "savings" if cid.startswith("S") else "kitchen_ops"
    return copy.deepcopy(load_cases(area)[cid][1])


def test_every_golden_case_passes_offline():
    cases, problems = offline_checks(area_names(), models())
    assert problems == []
    assert len(cases) >= 35


def test_check_sql_that_reads_gold_is_rejected(ctx):
    c = case("K04")
    c["check_sql"] = c["check_sql"].replace("{silver}.int_kitchen__orders_enriched", "{gold}.fct_orders")
    assert any("recompute the answer from silver" in p for p in check(ctx, "K04", c))


def test_expected_sql_must_read_the_metric_model(ctx):
    c = case("S01")
    c["expected_sql"] = c["expected_sql"].replace("fct_savings_daily", "agg_savings_flow_daily")
    assert any("does not read fct_savings_daily" in p for p in check(ctx, "S01", c))


def test_case_must_match_the_template_keys(ctx):
    c = case("S01")
    c["answer"] = 42
    assert any("template_case.yaml" in p for p in check(ctx, "S01", c))


def test_refusal_for_a_metric_the_kb_defines_is_stale(ctx):
    c = case("S16")
    c["rubric"]["missing"] = "net inflow"
    assert any("make it an answerable case" in p for p in check(ctx, "S16", c))


def test_a_metric_with_one_case_fails_coverage(monkeypatch):
    real = eval_golden.load_cases
    monkeypatch.setattr(eval_golden, "load_cases", lambda area: {k: v for k, v in real(area).items() if k not in ("S02", "S03")})
    _, problems = offline_checks(["savings"], models())
    assert any("balance.md has 1 golden cases" in p for p in problems)


def test_live_comparison_tolerates_rounding_but_not_a_wrong_answer():
    assert matches(Decimal("1000000.00"), 1000004.0)
    assert not matches(1000.0, 1100.0)
    assert matches("bank_transfer", "bank_transfer")
    assert not matches("K01", "K02")
    assert not matches(None, None)


@pytest.mark.parametrize("clock", ["current_date", "CURRENT_DATE", "current_timestamp()", "getdate()"])
def test_a_case_reading_the_clock_is_reported(clock, ctx):
    c = case("K04")
    c["expected_sql"] = c["expected_sql"].replace("date '{as_of}'", clock)
    assert check(ctx, "K04", c) == [
        f"evals/golden/kitchen_ops/K04.yaml reads {clock.lower().removesuffix('()')}; write date '{{as_of}}' so the case answers for the run's as-of date"]


def test_render_fills_the_as_of_date():
    sql = "select x from {gold}.t where d = date '{as_of}'"
    assert eval_golden.render(sql, "ANALYTICS.GOLD", "ANALYTICS.SILVER", date(2026, 12, 1)) == "select x from ANALYTICS.GOLD.t where d = date '2026-12-01'"


def test_live_without_an_as_of_is_refused():
    with pytest.raises(SystemExit) as e:
        eval_golden.main(["--live"])
    assert e.value.code == 2


def test_a_mistyped_as_of_is_refused():
    with pytest.raises(SystemExit) as e:
        eval_golden.main(["--as-of", "2026-13-45"])
    assert e.value.code == 2


@pytest.fixture
def warehouse(monkeypatch, tmp_path):
    asked, answers = [], {"max(date_day)": date(2026, 12, 1)}

    def scalar(conn, sql):
        asked.append(sql)
        return next((answer for text, answer in answers.items() if text in sql), 1)

    monkeypatch.setattr(sf, "connect", lambda: "connection")
    monkeypatch.setattr(sf, "scalar", scalar)
    monkeypatch.setattr(eval_golden, "RESULTS", tmp_path)
    for name in ("DBT_DEV_SCHEMA", "DW_DATABASE"):
        monkeypatch.delenv(name, raising=False)
    return asked, answers


@pytest.mark.parametrize("target, gold, silver", [
    ("dev", "ANALYTICS_DEV.dbt_dev_gold", "ANALYTICS_DEV.dbt_dev_silver"),
    ("staging", "ANALYTICS_STAGING.analytics_gold", "ANALYTICS_STAGING.analytics_silver"),
    ("prod", "ANALYTICS.gold", "ANALYTICS.silver"),
])
def test_each_target_reads_the_schemas_dbt_builds(warehouse, target, gold, silver):
    asked, _ = warehouse
    assert eval_golden.main(["--live", "--target", target, "--as-of", "2026-12-01"]) == 0
    assert any(f"from {gold}.fct_savings_daily" in sql for sql in asked)
    assert any(f"from {silver}.int_wallet__account_day" in sql for sql in asked)


def test_a_case_whose_two_answers_differ_fails_the_live_run(warehouse, capsys):
    _, answers = warehouse
    answers["_gold.fct_deposit_funnel_daily\nwhere date_day = date '2026-12-01'"] = 0.5
    assert eval_golden.main(["--live", "--as-of", "2026-12-01"]) == 1
    assert "S14: gold answers 0.5, silver recomputes 1" in capsys.readouterr().out


def test_a_second_run_for_the_same_day_keeps_the_first_result(warehouse, tmp_path):
    for _ in range(2):
        eval_golden.main(["--live", "--as-of", "latest"])
    files = list(tmp_path.glob("2026-12-01-*.json"))
    assert len(files) == 2
    assert {json.loads(file.read_text(encoding="utf-8"))["_meta"]["as_of"] for file in files} == {"2026-12-01"}


def test_latest_on_an_empty_gold_table_stops_the_run(warehouse, tmp_path, capsys):
    asked, answers = warehouse
    answers["max(date_day)"] = None
    assert eval_golden.main(["--live", "--as-of", "latest"]) == 1
    assert "ANALYTICS_DEV.dbt_dev_gold.agg_kitchen_daily is empty" in capsys.readouterr().out
    assert len(asked) == 1 and not list(tmp_path.iterdir())
