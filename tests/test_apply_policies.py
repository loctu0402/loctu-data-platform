import json
import re
from types import SimpleNamespace

import pytest
import yaml
from jinja2 import Environment
from kb import MANIFEST, ROOT

needs_manifest = pytest.mark.skipif(not MANIFEST.exists(), reason="run make parse first")
MACRO = (ROOT / "dbt" / "macros" / "apply_policies.sql").read_text(encoding="utf-8")
DATABASES = {"prod": "ANALYTICS", "staging": "ANALYTICS_STAGING"}


class Relation:
    def __init__(self, name, kind):
        self.name, self.type = name, kind

    def __str__(self):
        return self.name


def statements(target="prod", protected=(), missing=(), queries=None):
    nodes = json.loads(MANIFEST.read_text(encoding="utf-8"))["nodes"]
    prefix = "" if target == "prod" else "analytics_"
    for node in nodes.values():
        node.update(database=DATABASES.get(target, target), schema=prefix + (node["config"].get("schema") or ""))

    def get_relation(database, schema, alias):
        if alias not in missing:
            return Relation(f"{database}.{schema}.{alias}", "view" if schema.endswith("silver") else "table")

    def run_query(sql):
        if queries is not None:
            queries.append(sql)
        return SimpleNamespace(columns=[SimpleNamespace(values=lambda: tuple(protected))])

    text = Environment(extensions=["jinja2.ext.do"]).from_string(MACRO + "{{ apply_policies() }}").render(
        execute=True,
        target=SimpleNamespace(name=target, database=DATABASES.get(target, target)),
        graph=SimpleNamespace(nodes=nodes),
        adapter=SimpleNamespace(get_relation=get_relation),
        run_query=run_query,
        generate_schema_name=lambda name, node: prefix + name,
        log=lambda message, info: "",
    )
    return [" ".join(statement.split()) for statement in text.split(";") if statement.strip()]


@needs_manifest
def test_every_relation_with_the_phone_gets_the_mask():
    masks = sorted(statement for statement in statements() if "masking policy" in statement)
    tail = "modify column customer_phone set masking policy ANALYTICS.GOVERNANCE.MASK_PHONE force"
    assert masks == [
        f"alter table ANALYTICS.gold.fct_orders {tail}",
        f"alter view ANALYTICS.silver.int_kitchen__orders_enriched {tail}",
        f"alter view ANALYTICS.silver.stg_kitchen__orders {tail}",
    ]
    carriers = [path.stem for path in (ROOT / "dbt" / "models").rglob("*.sql") if "customer_phone" in path.read_text(encoding="utf-8")]
    assert sorted(carriers) == ["fct_orders", "int_kitchen__orders_enriched", "stg_kitchen__orders"]


@needs_manifest
def test_every_gold_table_with_rows_per_kitchen_gets_the_row_policy():
    added = sorted(statement for statement in statements() if "row access policy" in statement)
    assert added == [
        f"alter table ANALYTICS.gold.{table} add row access policy ANALYTICS.GOVERNANCE.KITCHEN_ROWS on (kitchen_id)"
        for table in ("agg_kitchen_daily", "agg_kitchen_target_monthly", "fct_orders")
    ]
    models = [model for path in (ROOT / "dbt/models/gold").rglob("_*__models.yml") for model in yaml.safe_load(path.read_text(encoding="utf-8"))["models"]]
    with_kitchens = {model["name"] for model in models if "kitchen_id" in {column["name"] for column in model["columns"]}}
    assert with_kitchens == {"agg_kitchen_daily", "agg_kitchen_target_monthly", "fct_orders", "dim_kitchen"}


@needs_manifest
def test_a_second_run_adds_no_row_policy_and_a_rebuilt_table_gets_it_back():
    kept = ("analytics.gold.fct_orders", "analytics.gold.agg_kitchen_daily")
    added = [statement for statement in statements(protected=kept) if "row access policy" in statement]
    assert len(added) == 1 and "agg_kitchen_target_monthly" in added[0]


@needs_manifest
def test_the_grants_come_after_every_policy_and_name_five_tables_for_the_partner():
    found = statements()
    first_grant = next(place for place, statement in enumerate(found) if statement.startswith("grant"))
    assert all(statement.startswith("alter") for statement in found[:first_grant])
    assert found[first_grant:first_grant + 2] == [
        f"grant select on all tables in schema ANALYTICS.gold to role {role}" for role in ("PLATFORM_ANALYST", "PLATFORM_PII_READER")]
    assert sorted(found[first_grant + 2:]) == [
        f"grant select on table ANALYTICS.gold.{table} to role PLATFORM_KITCHEN_PARTNER"
        for table in ("agg_kitchen_daily", "agg_kitchen_target_monthly", "dim_date", "dim_kitchen", "fct_orders")
    ]


@needs_manifest
def test_staging_uses_the_policies_of_production_on_its_own_tables():
    queries = []
    found = statements("staging", queries=queries)
    assert all("ANALYTICS.GOVERNANCE." in statement for statement in found if "policy" in statement)
    assert all(re.search(r" ANALYTICS_STAGING\.analytics_(gold|silver)\b", statement) for statement in found)
    assert len(queries) == 1 and "policy_name => 'ANALYTICS.GOVERNANCE.KITCHEN_ROWS'" in queries[0]


@needs_manifest
def test_a_relation_that_is_not_built_yet_is_left_out():
    assert statements(missing=("fct_orders",)) == [statement for statement in statements() if "fct_orders" not in statement]


@needs_manifest
@pytest.mark.parametrize("target", ["dev", "ci", "structure"])
def test_the_macro_does_nothing_on_the_other_targets(target):
    assert statements(target) == []


def test_the_seed_maps_the_partner_to_one_kitchen():
    assert (ROOT / "dbt/seeds/kitchen_access.csv").read_text(encoding="utf-8").split() == ["role_name,kitchen_id", "PLATFORM_KITCHEN_PARTNER,K03"]


def test_the_macro_runs_at_the_end_of_every_dbt_run():
    assert yaml.safe_load((ROOT / "dbt/dbt_project.yml").read_text(encoding="utf-8"))["on-run-end"] == "{{ apply_policies() }}"


def test_a_freshness_check_does_not_run_the_macro():
    assert yaml.safe_load((ROOT / "dbt/dbt_project.yml").read_text(encoding="utf-8"))["flags"].get("source_freshness_run_project_hooks") is False
