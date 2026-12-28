import yaml
from kb import ROOT, read_atom, table_rows

LEGACY_TABLES = ["gold.agg_kitchen_daily", "gold.agg_savings_flow_daily", "gold.dim_account", "gold.fct_deposit_funnel_daily",
                 "gold.fct_orders", "gold.fct_savings_daily", "silver.account_day"]
ROWS = yaml.safe_load((ROOT / "migration" / "parity.yml").read_text(encoding="utf-8"))
INVENTORY = read_atom(ROOT / "migration" / "inventory.md")


def layer(name):
    return [row for row in ROWS if row["layer"] == name]


def gold_columns():
    return {model["name"]: {column["name"] for column in model["columns"]}
            for path in (ROOT / "dbt" / "models" / "gold").glob("**/_*__models.yml")
            for model in yaml.safe_load(path.read_text(encoding="utf-8"))["models"]}


def test_every_legacy_table_is_compared_in_both_steps():
    assert len(layer("raw")) == 7
    assert sorted(row["legacy_table"] for row in layer("one_to_one")) == LEGACY_TABLES
    assert {row["legacy_table"] for row in layer("layered") if row["legacy_table"]} == {row["target_model"] for row in layer("one_to_one")}


def test_every_known_difference_has_a_reason():
    assert not [(row["target_model"], difference.get("column")) for row in ROWS
                for difference in row.get("known_differences", []) if not difference.get("reason")]
    assert not [row["target_model"] for row in ROWS if not row["legacy_table"] and len(row.get("known_differences", [])) != 1]


def test_every_script_has_a_class_and_a_write_pattern():
    scripts = {f"{table.split('.')[1]}.sql" for table in LEGACY_TABLES}
    jobs = {row[0]: row[1] for row in table_rows(INVENTORY.section("Jobs"))}
    assert scripts <= set(jobs) and set(jobs.values()) <= {"keep", "merge", "split", "retire"}
    assert {row[0] for row in table_rows(INVENTORY.section("Write patterns"))} == scripts


def test_every_gold_model_has_a_layered_row():
    assert set(gold_columns()) <= {row["target_model"] for row in layer("layered")}


def test_every_gold_column_is_compared_or_explained():
    rows = {row["target_model"]: row for row in layer("layered")}
    unexplained = {(model, column) for model, columns in gold_columns().items() if rows[model]["legacy_table"]
                   for column in columns - set(rows[model]["compared_columns"])
                   - {difference["column"] for difference in rows[model].get("known_differences", [])}}
    assert not unexplained
