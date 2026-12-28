import re

import pytest
import yaml
from kb import ROOT

PAGE = (ROOT / "docs/erd.md").read_text(encoding="utf-8")
TYPES = {"fct": "fact", "dim": "dimension", "agg": "aggregate"}
MODELS = {model["name"]: model for path in (ROOT / "dbt/models/gold").rglob("_*__models.yml")
          for model in yaml.safe_load(path.read_text(encoding="utf-8"))["models"]}


def drawn(page):
    diagram = re.search(r"```mermaid\nerDiagram\n(.*?)```", page, re.S)[1]
    entities = {name: [line.split(maxsplit=2) for line in block.splitlines()]
                for name, block in re.findall(r'^    (\w+)\["\w+ \(\w+\)"\] \{\n(.*?)^    \}', diagram, re.M | re.S)}
    lines = set(re.findall(r"^    (\w+) \S+--\S+ (\w+) : (\w+)$", diagram, re.M))
    return entities, lines


def marked(entity, key):
    return {name for _, name, *keys in entity if key in "".join(keys).split(", ")}


def references(model):
    return {(re.search(r"'(\w+)'", test["relationships"]["arguments"]["to"])[1], model["name"], column["name"])
            for column in model["columns"] for test in column.get("data_tests", []) if "relationships" in test}


def erd_problems(page):
    entities, lines = drawn(page)
    problems = [f"{name} is only on one side" for name in entities.keys() ^ MODELS.keys()]
    for name in entities.keys() & MODELS.keys():
        model = MODELS[name]
        contract = {(column["data_type"].partition("(")[0], column["name"]) for column in model["columns"]}
        if not {(kind, column) for kind, column, *_ in entities[name]} <= contract:
            problems.append(f"{name} has a column that its contract does not have")
        if marked(entities[name], "PK") != set(model["config"]["meta"]["grain"].split(" x ")):
            problems.append(f"{name} has other PK columns than its grain")
        if marked(entities[name], "FK") != {column for _, _, column in references(model)}:
            problems.append(f"{name} has other FK columns than its relationships tests")
    declared = set().union(*[references(model) for model in MODELS.values()])
    return problems + [f"{parent} to {child} on {column} is only on one side" for parent, child, column in lines ^ declared]


def test_the_erd_names_every_gold_model_and_its_keys():
    assert erd_problems(PAGE) == []


@pytest.mark.parametrize("old, new, problem", [
    ('dim_account["dim_account (dimension)"]', 'dim_wallet["dim_wallet (dimension)"]', "dim_account is only on one side"),
    ("varchar segment PK", "varchar segment", "agg_savings_flow_daily has other PK columns than its grain"),
    ("varchar kitchen_id FK", "varchar kitchen_id", "fct_orders has other FK columns than its relationships tests"),
    ("boolean is_on_time", "boolean is_late", "fct_orders has a column that its contract does not have"),
    ("dim_date ||--o{ fct_orders : order_date\n", "", "dim_date to fct_orders on order_date is only on one side"),
    ("dim_date ||--o{ fct_orders : order_date", "dim_date ||--o{ fct_savings_daily : date_day", "dim_date to fct_savings_daily on date_day is only on one side"),
])
def test_an_erd_that_differs_from_a_contract_is_found(old, new, problem):
    assert PAGE.count(old) == 1
    assert problem in erd_problems(PAGE.replace(old, new))


def test_the_page_gives_the_type_and_the_grain_of_every_gold_model():
    for name, model in MODELS.items():
        kind = TYPES[name.partition("_")[0]]
        assert f'{name}["{name} ({kind})"]' in PAGE
        assert f"| `{name}` | {kind} | `{model['config']['meta']['grain']}` |" in PAGE
