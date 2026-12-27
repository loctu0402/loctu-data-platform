import copy

import pytest
from gate import area_problems, changelog_problems, contract_problems, metric_problems, term_problems
from ground import ground_problems
from kb import MANIFEST, area_names, codeowners, column_refs, load_area, models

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
    assert ground_problems(areas, models())[0] == []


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
