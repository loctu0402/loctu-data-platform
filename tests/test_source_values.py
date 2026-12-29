import pytest
import yaml
from conftest import SHORT
from kb import ROOT

from generator import build_world

SOURCES = {source["name"]: source for source in yaml.safe_load(
    (ROOT / "dbt/models/bronze/_bronze__sources.yml").read_text(encoding="utf-8"))["sources"]}


def accepted(source, table, column):
    [columns] = [found["columns"] for found in SOURCES[source]["tables"] if found["name"] == table]
    [tests] = [found.get("data_tests", []) for found in columns if found["name"] == column]
    return [test["accepted_values"]["arguments"]["values"] for test in tests if "accepted_values" in test]


@pytest.mark.parametrize("source, table, column", [
    ("wallet", "transactions", "status"),
    ("kitchen", "orders", "status"),
    ("kitchen", "orders", "platform"),
    ("kitchen_history", "orders", "status"),
    ("kitchen_history", "orders", "platform"),
])
def test_the_accepted_values_are_the_ones_the_source_writes(source, table, column):
    written = build_world(SHORT)[f"{source.removesuffix('_history')}.{table}"][column]
    assert [sorted(values) for values in accepted(source, table, column)] == [sorted(written.unique())]
