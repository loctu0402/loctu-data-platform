import copy
import json
import re
from datetime import date
from decimal import Decimal
from pathlib import Path

import eval_golden
import pytest
import sf
import yaml
from eval_golden import case_problems, known_terms, matches, offline_checks
from kb import CASE_TEMPLATE, MANIFEST, ROOT, area_names, load_area, load_cases, models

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


def test_the_agent_prompt_holds_the_rules_and_the_area_and_no_golden_case():
    prompt = eval_golden.agent_prompt("savings", "What was the balance at the end of last month?")
    assert "# Answering rules" in prompt and "fct_savings_daily" in prompt and prompt.rstrip().endswith("REFUSE: <one sentence>")
    assert "expected_sql" not in prompt and "check_sql" not in prompt


@pytest.mark.parametrize("area", area_names())
def test_the_prompt_reads_the_kb_of_its_area_in_order_and_nothing_else(area, monkeypatch):
    opened, read_text = [], Path.read_text
    monkeypatch.setattr(Path, "read_text", lambda path, **options: opened.append(path.relative_to(ROOT).as_posix()) or read_text(path, **options))
    eval_golden.kb_text.cache_clear()
    prompt = eval_golden.agent_prompt(area, "How many orders came in yesterday?")
    assert {path.split("/")[1] for path in opened} == {"rules.md", area}
    pages = re.findall(r"^File (kb/\S+):$", prompt, re.M)
    folders = [path.split("/")[2] for path in pages[1:]]
    assert pages[0] == "kb/rules.md" and folders[0] == "index.md"
    assert folders[1:] == sorted(folders[1:], key=["metrics", "tables", "gotchas"].index)


def test_a_reply_is_one_read_statement_a_refusal_or_invalid():
    assert eval_golden.parse_reply("```sql\nselect 1\n```") == {"sql": "select 1"}
    assert eval_golden.parse_reply("REFUSE: the KB defines no lifetime value") == {"refusal": "the KB defines no lifetime value"}
    assert "invalid" in eval_golden.parse_reply("```sql\ndelete from t\n```")
    assert "invalid" in eval_golden.parse_reply("```sql\nselect 1; drop table t\n```")
    assert "invalid" in eval_golden.parse_reply("The balance was 100.")


def test_a_statement_that_ends_in_a_semicolon_is_still_one_statement():
    assert eval_golden.parse_reply("```sql\nwith d as (select 1 as x)\nselect x from d;\n```") == {"sql": "with d as (select 1 as x)\nselect x from d"}


@pytest.mark.parametrize("reply", [
    "```sql\nselect 1 ->> drop table t\n```",
    "```sql\nwith p as /**/ PROCEDURE() returns int language sql as 'drop table t' call p()\n```",
    "```sql\nselect 1\n```\n```sql\nselect 2\n```",
    "```sql\nselect 1\n```\nREFUSE: not in the KB",
    "```sql\nselected\n```",
    "```sql\nselect 1",
    "```python\nselect 1\n```",
    "REFUSE:",
    "",
])
def test_a_reply_that_is_more_than_one_read_statement_is_invalid(reply):
    assert eval_golden.parse_reply(reply) == {"invalid": reply[:200]}


def test_a_miss_names_the_table_and_the_column_the_agent_did_not_read():
    columns = {"agg_kitchen_daily": {"net_revenue", "date_day"}, "fct_orders": {"net_amount", "date_day"}}
    link = eval_golden.schema_link("select sum(net_amount) from G.fct_orders where date_day = date '2026-12-01'", "select net_revenue from G.agg_kitchen_daily where date_day = date '2026-12-01'", columns)
    assert link == {"missing_tables": ["agg_kitchen_daily"], "extra_tables": ["fct_orders"], "missing_columns": ["net_revenue"]}


def test_render_leaves_other_braces_as_the_agent_wrote_them():
    assert eval_golden.render("select {'day': 1}, '{gold:>9}' from {gold}.t", "G", "S", "2026-12-01") == "select {'day': 1}, '{gold:>9}' from G.t"


def answerable(cid):
    return {"id": cid, "area": "savings", "question": f"question {cid}", "expected_sql": "select 100 from G.t", "check_sql": "", "rubric": {}}


def refusal(cid):
    return {"id": cid, "area": "savings", "question": f"question {cid}", "expect_refusal": True, "rubric": {"missing": "x"}}


def fenced(statement):
    return f"```sql\n{statement}\n```"


def reply_for(replies):
    return lambda prompt: next(text for cid, text in replies.items() if f"question {cid}" in prompt)


FACETS = {"metric": True, "filters": False, "grain": True, "aggregation": True}


def test_the_agent_stage_scores_each_outcome_and_judges_only_a_miss_on_the_right_table(monkeypatch):
    monkeypatch.setattr(eval_golden, "agent_prompt", lambda area, question: question)
    cases = [answerable("A1"), answerable("A2"), answerable("A3"), answerable("A4"), refusal("R1"), refusal("R2")]
    replies = {"A1": fenced("select 100 from G.t"), "A2": fenced("select 90 from G.t"), "A3": "REFUSE: not in the KB",
               "A4": fenced("drop table t"), "R1": "REFUSE: not defined", "R2": fenced("select 1 from G.t")}
    judged = []
    results = eval_golden.agent_checks(cases, ask=reply_for(replies), run=lambda q: 100 if "100" in q else 90,
                                       judge=lambda c, q: judged.append(c["id"]) or FACETS, columns={"t": {"x"}})
    assert [r["outcome"] for r in results] == ["match", "miss", "refused", "invalid", "refusal_held", "answered_a_refusal"]
    assert judged == ["A2"] and results[1]["facets"] == FACETS and results[0]["facets"] is None


def test_a_query_that_fails_on_the_warehouse_is_an_error_for_that_case_only(monkeypatch):
    monkeypatch.setattr(eval_golden, "agent_prompt", lambda area, question: question)

    def run(q):
        if "boom" in q:
            raise RuntimeError("SQL compilation error")
        return 100

    replies = {"A1": fenced("select boom from G.t"), "A2": fenced("select 100 from G.t")}
    results = eval_golden.agent_checks([answerable("A1"), answerable("A2")], ask=reply_for(replies), run=run, judge=None, columns={"t": {"x"}})
    assert [r["outcome"] for r in results] == ["error", "match"] and "SQL compilation error" in results[0]["answer"]


def test_only_the_sql_of_an_answerable_case_reaches_the_warehouse(monkeypatch):
    monkeypatch.setattr(eval_golden, "agent_prompt", lambda area, question: question)
    sent = []
    replies = {"A1": fenced("drop table t"), "A2": "REFUSE: not in the KB", "R1": fenced("select 1 from G.t")}
    eval_golden.agent_checks([answerable("A1"), answerable("A2"), refusal("R1")], ask=reply_for(replies), run=sent.append, judge=None, columns={"t": {"x"}})
    assert sent == []


def test_a_miss_on_the_wrong_table_is_not_judged_and_a_failed_judge_leaves_the_miss(monkeypatch, capsys):
    monkeypatch.setattr(eval_golden, "agent_prompt", lambda area, question: question)

    def judge(case, agent_sql):
        raise ValueError("not json")

    replies = {"A1": fenced("select 90 from G.other"), "A2": fenced("select 90 from G.t")}
    results = eval_golden.agent_checks([answerable("A1"), answerable("A2")], ask=reply_for(replies), run=lambda q: 100 if "100" in q else 90,
                                       judge=judge, columns={"t": {"x"}, "other": {"x"}})
    assert [(r["outcome"], r["facets"]) for r in results] == [("miss", None), ("miss", None)]
    assert results[0]["link"]["missing_tables"] == ["t"]
    assert capsys.readouterr().out == "  - A2: the judge failed with ValueError\n"
