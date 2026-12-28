import re

import yaml
from build_semantic import DIMENSIONS, served
from kb import KB, ROOT

EXPOSURES = {exposure["name"]: {re.search(r"'(\w+)'", dependency)[1] for dependency in exposure["depends_on"]}
             for exposure in yaml.safe_load((ROOT / "dbt/models/gold/_exposures.yml").read_text(encoding="utf-8"))["exposures"]}


def test_the_exposures_are_the_three_readers_of_gold():
    assert set(EXPOSURES) == {"kitchen_revenue_dashboard", "daily_report", "semantic_view_kitchen_revenue"}


def test_the_exposure_of_the_report_lists_the_tables_it_fetches():
    report = (ROOT / "report/daily_report.py").read_text(encoding="utf-8")
    assert EXPOSURES["daily_report"] == set(re.findall(r"\{schema\}\.(\w+)", report))


def test_the_exposure_of_the_semantic_view_lists_the_tables_it_reads():
    metrics, _ = served(KB)
    assert EXPOSURES["semantic_view_kitchen_revenue"] == {metric.meta["model"] for metric in metrics} | set(DIMENSIONS)
