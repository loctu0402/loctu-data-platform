import re

import sqlfluff
import yaml
from build_semantic import VIEWS, render
from kb import KB, ROOT
from parity import CONFIG, load_config

EXPOSURES = {exposure["name"]: {re.search(r"'(\w+)'", dependency)[1] for dependency in exposure["depends_on"]}
             for exposure in yaml.safe_load((ROOT / "dbt/models/gold/_exposures.yml").read_text(encoding="utf-8"))["exposures"]}


def test_the_exposures_are_the_four_readers_of_gold():
    assert set(EXPOSURES) == {"kitchen_revenue_dashboard", "daily_report", "semantic_view_kitchen_revenue", "semantic_view_load_health"}


def test_the_exposure_of_the_report_lists_the_tables_it_fetches():
    report = (ROOT / "report/daily_report.py").read_text(encoding="utf-8")
    assert EXPOSURES["daily_report"] == set(re.findall(r"\{schema\}\.(\w+)", report))


def test_the_exposure_of_each_semantic_view_lists_the_tables_it_reads():
    for area, (view, _) in VIEWS.items():
        assert EXPOSURES[f"semantic_view_{view.lower()}"] == {name.lower() for name in re.findall(r"ANALYTICS\.GOLD\.(\w+)", render(KB, area))}


def test_the_dashboard_spec_reads_the_tables_of_its_exposure_and_names_real_golden_cases():
    spec = (ROOT / "docs/dashboard-spec.md").read_text(encoding="utf-8")
    statements = re.findall(r"```sql\n(.*?)```", spec, re.S)
    for statement in statements:
        sqlfluff.parse(statement.format(as_of="2026-12-01"), dialect="snowflake")
    assert EXPOSURES["kitchen_revenue_dashboard"] == set(re.findall(r"ANALYTICS\.GOLD\.(\w+)", "".join(statements)))
    assert set(re.findall(r"\b[KMS]\d\d\b", spec)) <= {path.stem for path in (ROOT / "evals/golden").rglob("*.yaml")}
    [tile] = [row for row in load_config(CONFIG) if row.get("reader") == "dashboard"]
    assert tile["target_sql"] in statements
