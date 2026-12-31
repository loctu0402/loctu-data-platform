import copy
import json
import re
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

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
    assert len(cases) >= 38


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


@pytest.mark.parametrize("answer, check, equal", [
    (0.0379, 0.04, False),
    (0.0401, 0.04, True),
    (0.0101, 0.01, True),
    (Decimal("0.042"), 0.0449, False),
    (100.4, 100, True),
    (101, 100, False),
    (0, 0, True),
    (date(2026, 12, 1), date(2026, 12, 1), True),
    (date(2026, 12, 1), 5, False),
    ([(5,), (6,)], 5, False),
])
def test_answers_are_equal_within_half_a_percent_or_one_step_of_four_decimals(answer, check, equal):
    assert matches(answer, check) is equal


@pytest.mark.parametrize("clock", ["current_date", "CURRENT_DATE", "current_timestamp()", "getdate()", "systimestamp()"])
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
    assert "write no comments, no double quotes and no dollar signs" in prompt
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
    "```sql\nselect 1 ->> select 2\n```",
    "```sql\nalter session unset statement_timeout_in_seconds\n```",
    "```sql\nwith p as /**/ PROCEDURE() returns int language sql as 'drop table t' call p()\n```",
    "```sql\nselect 1\n```\n```sql\nselect 2\n```",
    "```sql\nselect 1\n```\nREFUSE: not in the KB",
    "```sql\nwith d as (select 1 as x) delete from {gold}.fct_orders\n```",
    "```sql\nwith d as (select 1 as x) insert into {gold}.fct_orders select x from d\n```",
    "```sql\nselect 1 into t\n```",
    "```sql\nselected\n```",
    "```sql\nselect 1",
    "```python\nselect 1\n```",
    "REFUSE:",
    "",
])
def test_a_reply_that_is_more_than_one_read_statement_is_invalid(reply):
    assert eval_golden.parse_reply(reply) == {"invalid": reply[:200]}


HIDDEN_RAW = r"select '\' as a, ', (select max(b) from RAW.A.B) as z -- '" + "\nfrom {gold}.t"


@pytest.mark.parametrize("statement", [
    "select x from {silver}.stg_kitchen__orders",
    "select '{silver}' as x from {gold}.fct_orders",
    "select x from RAW.PUBLIC.T",
    "select x from T",
    "select f.x from {gold}.fct_orders as f, RAW.PUBLIC.T",
    "select f.x from {gold}.fct_orders as f join /* gold */ RAW.PUBLIC.T as t on f.x = t.x",
    "select 1 where 1 in (select x from RAW.PUBLIC.T)",
    "select count(*) from table(information_schema.query_history())",
    "select information_schema.query_history()",
    "select $1 from @~/x",
    "select x from table(result_scan(last_query_id()))",
    "select result_scan(last_query_id())",
    "select x from identifier('RAW.PUBLIC.T')",
    "select system$cancel_all_queries(1)",
    "select system$wait(600)",
    "select snowflake.cortex.complete('model', 'text')",
    "select ai_complete('model', 'text')",
    "select s.nextval",
    "select current_date",
    "select count(*) from {gold}.fct_orders where order_date < getdate()",
    "select from where",
    "select * from semantic_view(ANALYTICS.SILVER.v metrics m)",
    "select x from to_query('select * from RAW.A.B')",
    "select x from stream('RAW.A.B')",
    "select x from query_history()",
    "select x from my_func(1)",
    "select t.x from {gold}.t as t, lateral flatten(input => t.a)",
    f"-- sqlfluff:dialect:postgres\n{HIDDEN_RAW}",
    HIDDEN_RAW.replace("\nfrom", "\n-- sqlfluff:dialect:postgres\nfrom"),
    f"{HIDDEN_RAW}\n-- sqlfluff:dialect:postgres",
    "select count(*) from {gold}.fct_orders where order_date < systimestamp()",
    "select $a$ ', (select max(customer_phone) from RAW.KITCHEN.ORDERS), ' $a$ from {gold}.t",
    r'select 1 as "a\", (select max(b) from RAW.A.B) as z, 2 as " from {gold}.t --"',
    "select setvariable('a', '1')",
    """select "SETVARIABLE"('a', '1')""",
    "select setvariable/**/('a', '1')",
    "select getdate/**/()",
    "select sysdate/**/()",
    "select systimestamp /*a*/ ()",
    'select "GETDATE"()',
    'select "SYSDATE"()',
    "select max(x) from gold_schema.t",
    "select max(x) from {gold}.t at(offset => -60)",
    "select max(x) from {gold}.t before(statement => 'a')",
    "with d as (select date_day from {gold}.fct_orders) select max(d.date_day) from d -- the last day",
    "select max(x) from {gold}.t // the last day",
    "select max(x) /* the last day */ from {gold}.t",
    "select max(x) from {gold}.t # the last day",
    "select 1 as a -- one\r, (select max(b) from RAW.A.B) as z from {gold}.t",
    "select 1 as a -- one\u2028, (select max(b) from RAW.A.B) as z from {gold}.t",
])
def test_a_statement_that_reads_beyond_gold_is_invalid(statement):
    reply = f"```sql\n{statement}\n```"
    assert eval_golden.parse_reply(reply) == {"invalid": reply[:200]}


@pytest.mark.parametrize("statement", [
    *(case["expected_sql"].strip() for area in area_names() for _, case in load_cases(area).values() if "expected_sql" in case),
    "with d as (select date_day from {gold}.fct_orders) select max(d.date_day) from d",
    "select count(*) from {gold}.fct_orders where extract(month from order_date) = 12",
    "select f.x from {gold}.fct_orders as f, {gold}.dim_date as d where f.x = d.x",
    "select max(x) from (select x from {gold}.fct_orders) as orders",
])
def test_the_gate_takes_every_expected_statement(statement):
    assert eval_golden.parse_reply(f"```sql\n{statement}\n```") == {"sql": statement}


def test_a_miss_names_the_table_and_the_column_the_agent_did_not_read():
    columns = {"agg_kitchen_daily": {"net_revenue", "date_day"}, "fct_orders": {"net_amount", "date_day"}}
    link = eval_golden.schema_link("select sum(net_amount) from G.fct_orders where date_day = date '2026-12-01'", "select net_revenue from G.agg_kitchen_daily where date_day = date '2026-12-01'", columns)
    assert link == {"missing_tables": ["agg_kitchen_daily"], "extra_tables": ["fct_orders"], "missing_columns": ["net_revenue"]}


def test_render_leaves_other_braces_as_the_agent_wrote_them():
    assert eval_golden.render("select {'day': 1}, '{gold:>9}' from {gold}.t", "G", "S", "2026-12-01") == "select {'day': 1}, '{gold:>9}' from G.t"


def answerable(cid):
    return {"id": cid, "area": "savings", "question": f"question {cid}", "expected_sql": "select 100 from {gold}.t", "check_sql": "", "rubric": {}}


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
    replies = {"A1": fenced("select 100 from {gold}.t"), "A2": fenced("select 90 from {gold}.t"), "A3": "REFUSE: not in the KB",
               "A4": fenced("drop table t"), "R1": "REFUSE: not defined", "R2": fenced("select 1 from {gold}.t")}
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

    replies = {"A1": fenced("select boom from {gold}.t"), "A2": fenced("select 100 from {gold}.t")}
    results = eval_golden.agent_checks([answerable("A1"), answerable("A2")], ask=reply_for(replies), run=run, judge=None, columns={"t": {"x"}})
    assert [r["outcome"] for r in results] == ["error", "match"] and "SQL compilation error" in results[0]["answer"]


@pytest.mark.parametrize("broken, message", [("90", "the agent's query failed: no such column"), ("100", "the expected query failed: no such column")])
def test_an_error_says_which_query_failed(monkeypatch, broken, message):
    monkeypatch.setattr(eval_golden, "agent_prompt", lambda area, question: question)

    def run(q):
        if broken in q:
            raise RuntimeError("no such column")
        return 1

    [result] = eval_golden.agent_checks([answerable("A1")], ask=reply_for({"A1": fenced("select 90 from {gold}.t")}), run=run, judge=None, columns={"t": {"x"}})
    assert (result["outcome"], result["answer"]) == ("error", message)


def test_a_reply_that_cannot_be_read_is_not_blamed_on_the_model_call(monkeypatch):
    def reads_only_gold(sql):
        raise RecursionError("too deep")

    monkeypatch.setattr(eval_golden, "reads_only_gold", reads_only_gold)
    [result] = eval_golden.agent_checks([answerable("A1")], ask=lambda prompt: fenced("select 1 from {gold}.t"), run=None, judge=None, columns={"t": {"x"}})
    assert (result["outcome"], result["answer"]) == ("error", "the reading of the reply failed: too deep")


def test_an_answer_of_another_type_or_shape_is_a_miss_with_its_link(monkeypatch):
    monkeypatch.setattr(eval_golden, "agent_prompt", lambda area, question: question)
    replies = {"A1": fenced("select day from {gold}.t"), "A2": fenced("select many from {gold}.t")}
    answers = {"day": date(2026, 12, 1), "many": [(100,), (90,)]}
    results = eval_golden.agent_checks([answerable("A1"), answerable("A2")], ask=reply_for(replies), run=lambda q: next((a for name, a in answers.items() if name in q), 100),
                                       judge=lambda c, q: FACETS, columns={"t": {"x"}})
    assert [(r["outcome"], r["facets"]) for r in results] == [("miss", FACETS), ("miss", FACETS)]
    assert results[0]["link"] == {"missing_tables": [], "extra_tables": [], "missing_columns": []}


def test_only_the_sql_of_an_answerable_case_reaches_the_warehouse(monkeypatch):
    monkeypatch.setattr(eval_golden, "agent_prompt", lambda area, question: question)
    sent = []
    replies = {"A1": fenced("drop table t"), "A2": "REFUSE: not in the KB", "R1": fenced("select 1 from {gold}.t")}
    eval_golden.agent_checks([answerable("A1"), answerable("A2"), refusal("R1")], ask=reply_for(replies), run=sent.append, judge=None, columns={"t": {"x"}})
    assert sent == []


def test_a_miss_on_the_wrong_table_is_not_judged_and_a_failed_judge_leaves_the_miss(monkeypatch, capsys):
    monkeypatch.setattr(eval_golden, "agent_prompt", lambda area, question: question)

    def judge(case, agent_sql):
        raise ValueError("not json")

    replies = {"A1": fenced("select 90 from {gold}.other"), "A2": fenced("select 90 from {gold}.t")}
    results = eval_golden.agent_checks([answerable("A1"), answerable("A2")], ask=reply_for(replies), run=lambda q: 100 if "100" in q else 90,
                                       judge=judge, columns={"t": {"x"}, "other": {"x"}})
    assert [(r["outcome"], r["facets"]) for r in results] == [("miss", None), ("miss", None)]
    assert results[0]["link"]["missing_tables"] == ["t"]
    assert capsys.readouterr().out == "  - A2: the judge failed with ValueError\n"


@pytest.fixture
def agent(warehouse, monkeypatch):
    asked, answers = warehouse
    roles, requests, replies = [], [], {}

    def create(**request):
        requests.append(request)
        content = request["messages"][0]["content"]
        prompt = content if isinstance(content, str) else "".join(block["text"] for block in content)
        if "output_config" in request:
            text = json.dumps(FACETS)
        else:
            text = next((reply for question, reply in replies.items() if question in prompt), "REFUSE: not in the KB")
        return SimpleNamespace(usage=SimpleNamespace(input_tokens=100, cache_creation_input_tokens=None, cache_read_input_tokens=900, output_tokens=10), stop_reason="end_turn",
                               content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=text)])

    client = SimpleNamespace(messages=SimpleNamespace(create=create))
    monkeypatch.setitem(sys.modules, "anthropic", SimpleNamespace(Anthropic=lambda: client))
    monkeypatch.setattr(sf, "connect", lambda role=None: roles.append(role) or "connection")
    monkeypatch.setattr(sf, "cell", sf.scalar, raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "stand-in")
    monkeypatch.setenv("AGENT_MODEL", "stand-in-model")
    monkeypatch.delenv("AGENT_TOKEN_CAP", raising=False)
    return SimpleNamespace(asked=asked, answers=answers, roles=roles, requests=requests, replies=replies, client=client)


AGENT_RUN = ["--agent", "--target", "staging", "--as-of", "2026-12-01"]


def test_the_agent_runs_as_the_analyst_with_a_timeout_and_keeps_every_reply(agent, tmp_path, capsys):
    agent.replies[case("S01")["question"]] = fenced("select aum_start from {gold}.fct_savings_daily where date_day = date '{as_of}'")
    agent.answers["select aum_start"] = 2
    assert eval_golden.main(AGENT_RUN) == 0
    assert agent.roles == ["PLATFORM_ANALYST"]
    assert agent.asked[:3] == ["use warehouse PLATFORM_MCP_WH", "alter session set statement_timeout_in_seconds = 30",
                               "select aum_start from ANALYTICS_STAGING.analytics_gold.fct_savings_daily where date_day = date '2026-12-01'"]
    assert len(agent.asked) == 4
    out = capsys.readouterr().out
    assert "  - S01: miss, the agent answers 2 and the case expects 1, missing columns: aum_end, not held: filters\n" in out
    assert out.endswith("eval agent: 0/32 answers match, 6/6 refusals held on staging for 2026-12-01; model stand-in-model\n")
    [file] = tmp_path.glob("agent-2026-12-01-*.json")
    saved = json.loads(file.read_text(encoding="utf-8"))
    assert set(saved["_meta"]) == {"as_of", "target", "model", "kb_commit", "generated_at", "tokens"}
    assert saved["_meta"]["tokens"] == {"input": 3900, "cache_write": 0, "cache_read": 35100, "output": 390}
    assert len(saved["results"]) == 38 and all(result["reply"] for result in saved["results"])


def test_the_kb_text_is_the_cached_block_of_every_question(agent):
    eval_golden.main(AGENT_RUN)
    for request in agent.requests:
        kb_block, question_block = request["messages"][0]["content"]
        assert kb_block["cache_control"] == {"type": "ephemeral"} and "cache_control" not in question_block
        assert kb_block["text"] in [eval_golden.kb_text(area) for area in area_names()]
        assert question_block["text"].startswith("\n\n# Question\n\n") and question_block["text"].endswith("REFUSE: <one sentence>")


def test_the_run_stops_when_its_tokens_pass_the_cap_and_asks_every_area_first(agent, monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("AGENT_TOKEN_CAP", "4000")
    assert eval_golden.main(AGENT_RUN) == 1
    assert len(agent.requests) == 4
    assert capsys.readouterr().out.endswith("model stand-in-model; passed the cap of 4000 tokens, 34 cases not asked\n")
    [file] = tmp_path.glob("agent-*.json")
    assert [result["id"] for result in json.loads(file.read_text(encoding="utf-8"))["results"]] == ["D01", "K01", "M01", "S01"]


def test_a_cap_reached_before_the_judge_stops_the_run_and_keeps_the_miss(agent, monkeypatch, tmp_path, capsys):
    agent.replies[case("S01")["question"]] = fenced("select aum_start from {gold}.fct_savings_daily")
    agent.answers["select aum_start"] = 2
    monkeypatch.setenv("AGENT_TOKEN_CAP", "4000")
    assert eval_golden.main(AGENT_RUN) == 1
    assert len(agent.requests) == 4
    out = capsys.readouterr().out
    assert "the judge failed" not in out and out.endswith("passed the cap of 4000 tokens, 34 cases not asked\n")
    [file] = tmp_path.glob("agent-*.json")
    assert json.loads(file.read_text(encoding="utf-8"))["results"][-1]["outcome"] == "miss"


def test_a_cap_that_is_not_a_number_opens_nothing(agent, monkeypatch, capsys):
    monkeypatch.setenv("AGENT_TOKEN_CAP", "300k")
    assert eval_golden.main(AGENT_RUN) == 1
    assert "  - AGENT_TOKEN_CAP is 300k; write a whole number of tokens" in capsys.readouterr().out
    assert agent.roles == [] and agent.requests == []


def test_a_kb_commit_that_cannot_be_read_stops_the_run_before_any_question(agent, monkeypatch):
    def git_files(*arguments):
        raise RuntimeError("not a git repository")

    monkeypatch.setattr(eval_golden, "git_files", git_files)
    with pytest.raises(RuntimeError):
        eval_golden.main(AGENT_RUN)
    assert agent.requests == []


def test_a_run_in_which_every_reply_is_cut_off_exits_with_1(agent, monkeypatch, capsys):
    cut = SimpleNamespace(usage=SimpleNamespace(input_tokens=1, cache_creation_input_tokens=0, cache_read_input_tokens=0, output_tokens=1), stop_reason="max_tokens", content=[SimpleNamespace(type="text", text="REFUSE: the")])
    monkeypatch.setattr(agent.client.messages, "create", lambda **request: cut)
    assert eval_golden.main(AGENT_RUN) == 1
    assert "  - S01: error, the message is in the result file\n" in capsys.readouterr().out


def test_the_agent_stage_on_dev_is_refused_before_any_connection(agent, capsys):
    with pytest.raises(SystemExit) as e:
        eval_golden.main(["--agent", "--target", "dev", "--as-of", "2026-12-01"])
    assert e.value.code == 2
    assert "PLATFORM_ANALYST has no grant on ANALYTICS_DEV" in capsys.readouterr().err
    assert agent.roles == [] and agent.requests == []


@pytest.mark.parametrize("message", [
    "SQL compilation error: Object 'ANALYTICS_STAGING.ANALYTICS_GOLD.FCT_SAVINGS_DAILY' does not exist or not authorized.",
    "SQL compilation error: View 'ANALYTICS_STAGING.ANALYTICS_GOLD.FCT_SAVINGS_DAILY' does not exist or not authorized.",
    "SQL compilation error: Schema 'ANALYTICS_STAGING.ANALYTICS_GOLD' does not exist or not authorized.",
    "SQL access control error: Insufficient privileges to operate on table 'FCT_SAVINGS_DAILY'",
])
@pytest.mark.parametrize("refused, step", [("aum_start", "the agent's query"), ("aum_end", "the expected query")])
def test_a_statement_refused_for_a_missing_privilege_stops_the_run(agent, monkeypatch, tmp_path, capsys, message, refused, step):
    agent.replies[case("S01")["question"]] = fenced("select aum_start from {gold}.fct_savings_daily")

    def cell(conn, sql):
        if refused in sql:
            raise RuntimeError(message)
        return 1

    monkeypatch.setattr(sf, "cell", cell)
    assert eval_golden.main(AGENT_RUN) == 1
    assert len(agent.requests) == 4
    out = capsys.readouterr().out
    assert "  - S01: no privilege, the message is in the result file\n" in out
    assert out.endswith("model stand-in-model; stopped because PLATFORM_ANALYST lacks a privilege, 34 cases not asked\n")
    [file] = tmp_path.glob("agent-*.json")
    assert json.loads(file.read_text(encoding="utf-8"))["results"][-1]["answer"] == f"{step} failed: {message}"


@pytest.mark.parametrize("message, outcome, reason", [
    ("Warehouse 'PLATFORM_MCP_WH' cannot be resumed because resource monitor 'PLATFORM_MCP_MONITOR' has exceeded its quota.", "no credits", "the resource monitor of the warehouse is exhausted"),
    ("Session expired - reauthentication required", "session expired", "the session on the warehouse has expired"),
    ("Server reported the session no longer exists", "session expired", "the session on the warehouse has expired"),
    ("Authentication token has expired.  The user must authenticate again.", "session expired", "the session on the warehouse has expired"),
])
def test_a_warehouse_that_refuses_every_statement_stops_the_run(agent, monkeypatch, capsys, message, outcome, reason):
    agent.replies[case("S01")["question"]] = fenced("select aum_start from {gold}.fct_savings_daily")

    def cell(conn, sql):
        raise RuntimeError(message)

    monkeypatch.setattr(sf, "cell", cell)
    assert eval_golden.main(AGENT_RUN) == 1
    assert len(agent.requests) == 4
    out = capsys.readouterr().out
    assert f"  - S01: {outcome}, the message is in the result file\n" in out
    assert out.endswith(f"model stand-in-model; stopped because {reason}, 34 cases not asked\n")


@pytest.mark.parametrize("name", [
    "Object 'ANALYTICS_STAGING.ANALYTICS_GOLD.FCT_WALLETS'",
    "View 'ANALYTICS_STAGING.ANALYTICS_GOLD.FCT_WALLETS'",
    "Function 'ANALYTICS_STAGING.ANALYTICS_GOLD.WALLET_AGE'",
    "Function 'WALLET_AGE'",
    "Object 'FCT_SAVINGS_DAILY'",
])
def test_a_name_the_model_made_up_does_not_stop_the_run(agent, monkeypatch, capsys, name):
    agent.replies[case("S01")["question"]] = fenced("select x from {gold}.fct_wallets")

    def cell(conn, sql):
        raise RuntimeError(f"SQL compilation error: {name} does not exist or not authorized.")

    monkeypatch.setattr(sf, "cell", cell)
    assert eval_golden.main(AGENT_RUN) == 0
    assert "  - S01: error, the message is in the result file\n" in capsys.readouterr().out


def test_a_model_call_that_is_not_authorized_is_an_error_of_that_call(monkeypatch):
    def ask(prompt):
        raise RuntimeError("the key is not authorized")

    results = eval_golden.agent_checks([answerable("A1"), answerable("A2")], ask=ask, run=None, judge=None, columns={"t": {"x"}})
    assert [result["outcome"] for result in results] == ["error", "error"]


@pytest.mark.parametrize("name", ["ANTHROPIC_API_KEY", "AGENT_MODEL"])
def test_the_agent_stage_without_a_key_or_a_model_opens_nothing(agent, monkeypatch, capsys, name):
    monkeypatch.setenv(name, "")
    assert eval_golden.main(AGENT_RUN) == 1
    assert f"  - {name} is empty, and --agent needs it" in capsys.readouterr().out
    assert agent.roles == [] and agent.requests == []


@pytest.mark.parametrize("arguments, message", [
    (["--agent", "--target", "staging"], "--agent needs --as-of"),
    (["--agent", "--as-of", "2026-12-01"], "and --target"),
    (["--agent", "--live", "--target", "staging", "--as-of", "2026-12-01"], "not allowed with argument"),
])
def test_the_agent_stage_needs_an_as_of_and_a_target_and_runs_alone(agent, capsys, arguments, message):
    with pytest.raises(SystemExit) as e:
        eval_golden.main(arguments)
    assert e.value.code == 2
    assert message in capsys.readouterr().err
