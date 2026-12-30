import sqlfluff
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
    assert not [(row.get("target_model") or row["name"], difference.get("column")) for row in ROWS
                for difference in row.get("known_differences", []) if not difference.get("reason")]
    assert not [row.get("target_model") or row["name"] for row in ROWS
                if not (row.get("legacy_table") or row.get("legacy_sql")) and len(row.get("known_differences", [])) != 1]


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


def test_every_compared_table_but_the_dimension_is_split_by_its_day():
    rows = [row for row in layer("one_to_one") + layer("layered") if row["legacy_table"]]
    assert {row["target_model"] for row in rows if "day_column" not in row} == {"one_to_one__dim_account", "dim_account"}
    assert {row["day_column"] for row in rows if "day_column" in row} == {"date_day", "order_date"}
    assert not [row["target_model"] for row in rows if "day_column" in row
                and not {row["day_column"], *row.get("split_by", [])} <= set(row["compared_columns"])]


def test_no_row_has_its_own_tolerance():
    assert not [row for row in ROWS if "tolerance" in row]


def test_the_serving_rows_cover_what_both_sides_serve():
    rows = layer("serving")
    assert sorted((row["reader"], row["name"]) for row in rows if row["legacy_sql"]) == [
        ("dashboard", "net_revenue"), ("report", "balance"), ("report", "cash_in"), ("report", "cash_out"), ("report", "churned_accounts"),
        ("report", "deposit_conversion"), ("report", "funded_accounts"), ("report", "net_flow"), ("report", "new_funded_accounts"),
        ("semantic_view", "net_revenue"), ("semantic_view", "on_time_rate"), ("semantic_view", "orders")]
    assert [row["name"] for row in rows if not row["legacy_sql"]] == ["revenue_vs_target"]
    assert {row["domain"] for row in rows} == {"kitchen_ops", "savings"}


def test_each_serving_statement_parses_in_its_dialect_and_names_the_as_of():
    for row in layer("serving"):
        for side, dialect in (("legacy_sql", "bigquery"), ("target_sql", "snowflake")):
            if row[side]:
                assert "{as_of}" in row[side]
                sqlfluff.parse(row[side].format(as_of="2026-12-01"), dialect=dialect)
