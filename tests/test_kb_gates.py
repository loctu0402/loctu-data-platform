import copy
import shutil

import build_glossary
import build_semantic
import gate
import ground
import pytest
from build_glossary import problems as glossary_problems
from build_semantic import problems as semantic_problems
from gate import area_problems, changelog_problems, contract_problems, metric_problems, term_problems
from ground import ground_problems, source_problems
from kb import KB, MANIFEST, area_names, codeowners, column_refs, load_area, load_sources, models

needs_manifest = pytest.mark.skipif(not MANIFEST.exists(), reason="run make parse first")


@pytest.fixture
def savings():
    return copy.deepcopy(load_area("savings"))


def test_every_area_passes_the_gate():
    rules = codeowners()
    areas = [load_area(n) for n in area_names()]
    assert [p for a in areas for p in area_problems(a, rules)] + term_problems(areas) == []


@needs_manifest
def test_contracts_and_ground_pass():
    areas = [load_area(n) for n in area_names()]
    assert contract_problems(models(), areas) == []
    assert ground_problems(areas, models())[0] + source_problems(areas, load_sources()) == []


def test_column_refs_skip_functions_keywords_and_strings():
    assert column_refs("sum(orders) - sum(completed_orders)") == {"orders", "completed_orders"}
    assert column_refs("kitchen_id = 'all' and platform is not null") == {"kitchen_id", "platform"}


def test_gate_catches_a_formula_reading_an_undeclared_column(savings):
    savings.metrics["net_flow"].meta["numerator"] = "sum(cash_in_amount)"
    assert any("cash_in_amount" in p for p in metric_problems(savings))


def test_gate_catches_a_source_contract_table_that_drifts(savings):
    m = savings.metrics["balance"]
    m.body = m.body.replace("| aum_end | numerator |", "| aum_end | numerator |\n| cash_in_amount | numerator |")
    assert any("Source contract" in p for p in metric_problems(savings))


def test_gate_catches_a_ratio_without_a_denominator(savings):
    savings.metrics["deposit_conversion"].meta["denominator"] = None
    assert any("denominator" in p for p in metric_problems(savings))


def test_gate_catches_a_missing_section_and_a_placeholder(savings):
    m = savings.metrics["balance"]
    m.body = m.body.replace("## Example", "## Sample").replace("The savings balance is", "<FILL the definition>")
    problems = area_problems(savings, codeowners())
    assert any("sections" in p for p in problems)
    assert any("placeholder" in p for p in problems)


def test_gate_catches_an_atom_the_index_does_not_link(savings):
    savings.index.body = savings.index.body.replace("(metrics/net_flow.md)", "(metrics/balance.md)")
    assert any("net_flow.md is not linked" in p for p in area_problems(savings, codeowners()))


def test_gate_catches_an_area_without_a_table(savings):
    savings.tables.clear()
    assert "kb/savings needs at least one table atom" in area_problems(savings, codeowners())


def test_gate_catches_owners_that_differ_from_codeowners(savings):
    savings.index.meta["owners"] = ["@someone-else"]
    assert any("CODEOWNERS" in p for p in area_problems(savings, codeowners()))


def test_gate_catches_a_synonym_claimed_by_two_metrics():
    areas = [copy.deepcopy(load_area(n)) for n in area_names()]
    kitchen = next(a for a in areas if a.name == "kitchen_ops")
    kitchen.metrics["orders"].meta["synonyms"].append("net inflow")
    assert any("net inflow" in p for p in term_problems(areas))


def test_gate_catches_a_changed_gold_model_without_a_new_changelog_entry(savings):
    reach = {"dbt/models/gold/savings/fct_savings_daily.sql": ["fct_savings_daily"]}
    names_it, names_another = "Interest rate cut, 20 October 2026", "Acquisition campaign, 9 to 15 November 2026"
    for new in ({}, {"savings": [names_another]}, {"kitchen_ops": [names_it]}):
        problems = changelog_problems(reach, new, [savings])
        assert len(problems) == 1 and "no new entry that names fct_savings_daily" in problems[0]
    assert changelog_problems(reach, {"savings": [names_it]}, [savings]) == []


def test_gate_catches_a_changed_silver_model_that_feeds_gold_without_a_new_changelog_entry(savings):
    path = "dbt/models/silver/int_wallet__account_day.sql"
    reach = {path: ["dim_account", "fct_savings_daily", "int_wallet__account_day"]}
    rate_cut, campaign = "Interest rate cut, 20 October 2026", "Acquisition campaign, 9 to 15 November 2026"
    problems = changelog_problems(reach, {}, [savings])
    assert len(problems) == 1 and f"names dim_account, fct_savings_daily, which the change to {path} reaches" in problems[0]
    assert "[dim_account](tables/dim_account.md), [fct_savings_daily](tables/fct_savings_daily.md)" in problems[0]
    problems = changelog_problems(reach, {"savings": [rate_cut]}, [savings])
    assert len(problems) == 1 and f"names dim_account, which the change to {path} reaches" in problems[0]
    assert changelog_problems(reach, {"savings": [rate_cut, campaign]}, [savings]) == []
    assert changelog_problems({"dbt/models/silver/app/stg_app__events.sql": ["stg_app__events"]}, {}, [savings]) == []


def test_gate_catches_a_changelog_entry_pasted_and_left_unfilled(savings):
    savings.changelog.body += "\n## <what changed>, <date>\n**Type:** refactor. **Affects:** [fct_savings_daily](tables/fct_savings_daily.md).\n"
    assert any("changelog.md still holds a template placeholder" in p for p in area_problems(savings, codeowners()))


@pytest.mark.parametrize("sql, form", [
    ("select safe_divide(1, 2)", "safe_divide("),
    ("select date_trunc(date_day, month) from gold.t", "date_trunc("),
    ("select date_day - interval 6 day from gold.t", "interval 6 day"),
    ("select 1 from `gold.t`", "from `"),
])
def test_gate_catches_a_bigquery_form_in_the_code_of_an_atom(savings, sql, form):
    savings.metrics["balance"].body += f"\n```sql\n{sql}\n```\n"
    assert area_problems(savings, codeowners()) == [f"kb/savings/metrics/balance.md holds BigQuery SQL: {form}"]


def test_gate_catches_a_bigquery_form_in_a_formula(savings):
    savings.metrics["deposit_conversion"].meta["numerator"] = "countif(is_first)"
    assert "kb/savings/metrics/deposit_conversion.md holds BigQuery SQL: countif(" in area_problems(savings, codeowners())


def test_a_metric_may_leave_serve_out_and_may_not_give_it_another_value(savings):
    assert "serve" not in savings.metrics["balance"].meta
    savings.metrics["balance"].meta["serve"] = "cube"
    assert area_problems(savings, codeowners()) == ["kb/savings/metrics/balance.md has serve: cube, and the only value is semantic"]


def test_gate_catches_a_semantic_view_that_the_kb_no_longer_generates(tmp_path):
    root = tmp_path / "kb"
    shutil.copytree(KB, root)
    assert semantic_problems(root) == []
    atom = root / "kitchen_ops" / "metrics" / "orders.md"
    atom.write_text(atom.read_text(encoding="utf-8").replace("numerator: sum(orders)", "numerator: sum(completed_orders)"), encoding="utf-8")
    stale = ["snowflake/semantic/kitchen_revenue.sql is not what the KB generates; run make semantic and commit the file"]
    assert semantic_problems(root) == stale


@needs_manifest
def test_the_gate_round_fails_on_a_stale_semantic_view(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(build_semantic, "OUT", tmp_path / "semantic")
    assert gate.main([]) == 1
    assert "  - snowflake/semantic/kitchen_revenue.sql is not what the KB generates" in capsys.readouterr().out


def test_gate_catches_a_glossary_that_the_kb_no_longer_generates(tmp_path):
    root = tmp_path / "kb"
    shutil.copytree(KB, root)
    assert glossary_problems(root) == []
    atom = root / "kitchen_ops" / "gotchas" / "recent-days-can-restate.md"
    atom.write_text(atom.read_text(encoding="utf-8").replace("end the period four days before", "end the period five days before"), encoding="utf-8")
    stale = ["plugin/kitchen-analytics/references/glossary.md is not what the KB generates; run make glossary and commit the file"]
    assert glossary_problems(root) == stale


@needs_manifest
def test_the_gate_round_fails_on_a_stale_glossary(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(build_glossary, "OUT", tmp_path / "glossary.md")
    assert gate.main([]) == 1
    assert "  - plugin/kitchen-analytics/references/glossary.md is not what the KB generates" in capsys.readouterr().out


@needs_manifest
def test_contract_gate_catches_a_gold_model_without_a_table_atom(savings):
    areas = [savings]
    assert any("fct_orders has no table atom" in p for p in contract_problems(models(), areas))


@needs_manifest
def test_ground_catches_a_renamed_contract_column(savings):
    contracts = models()
    contracts["fct_savings_daily"]["columns"]["balance_end"] = contracts["fct_savings_daily"]["columns"].pop("aum_end")
    problems = ground_problems([savings], contracts)[0]
    assert any("balance.md reads ['aum_end']" in p for p in problems)
    assert any("leaves out contract column balance_end" in p for p in problems)


@needs_manifest
def test_ground_catches_a_changed_column_type(savings):
    contracts = models()
    contracts["agg_savings_flow_daily"]["columns"]["accounts"] = "float"
    assert any("documents accounts as number" in p for p in ground_problems([savings], contracts)[0])


def test_gate_catches_a_table_atom_without_its_load_sources(savings):
    del savings.tables["fct_savings_daily"].meta["load_sources"]
    assert area_problems(savings, codeowners()) == [
        "kb/savings/tables/fct_savings_daily.md frontmatter differs from kb/_template/table.md: missing ['load_sources'], extra []"]


@pytest.mark.parametrize("declared", [None, [], "wallet_transactions"])
def test_ground_catches_a_table_atom_that_does_not_say_what_feeds_it(savings, declared):
    savings.tables["fct_savings_daily"].meta["load_sources"] = declared
    assert source_problems([savings], {"app_events", "wallet_transactions"}) == [
        "kb/savings/tables/fct_savings_daily.md needs a list of names under load_sources, or none"]


def test_ground_catches_a_load_source_that_nobody_measures(savings):
    savings.tables["fct_savings_daily"].meta["load_sources"] = ["wallet_transactions", "wallet_accounts"]
    savings.tables["dim_account"].meta["load_sources"] = "none"
    assert source_problems([savings], {"app_events", "wallet_transactions"}) == [
        "kb/savings/tables/fct_savings_daily.md names load sources ['wallet_accounts'], and agg_load_health_daily knows ['app_events', 'wallet_transactions']"]


@needs_manifest
def test_the_known_load_sources_are_the_accepted_values_of_the_health_model():
    assert load_sources() == {"kitchen_orders", "kitchen_deliveries", "wallet_transactions", "app_events"}


@needs_manifest
def test_the_ground_round_fails_on_an_unknown_load_source(savings, monkeypatch, capsys):
    savings.tables["fct_savings_daily"].meta["load_sources"] = ["wallet_accounts"]
    monkeypatch.setattr(ground, "load_area", lambda name: savings)
    assert ground.main([]) == 1
    assert "fct_savings_daily.md names load sources ['wallet_accounts']" in capsys.readouterr().out
