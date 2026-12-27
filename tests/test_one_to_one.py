from kb import ROOT, read_atom, table_rows
from parity import load_config

MODELS = {path.stem: path.read_text(encoding="utf-8") for path in (ROOT / "dbt" / "models" / "one_to_one").glob("*.sql")}


def test_every_row_of_the_configuration_has_its_model():
    assert set(MODELS) == {row["target_model"] for row in load_config(ROOT / "migration" / "parity.yml") if row["layer"] == "one_to_one"}


def test_each_model_keeps_the_write_pattern_of_its_script():
    patterns = table_rows(read_atom(ROOT / "migration" / "inventory.md").section("Write patterns"))
    for script, _, strategy, unique_key, lookback, *_ in patterns:
        text = MODELS[f"one_to_one__{script.removesuffix('.sql')}"]
        assert f"incremental_strategy='{strategy}'" in text and f"unique_key='{unique_key}'" in text, script
        if lookback == "none":
            assert "dateadd(day, -" not in text, script
        else:
            assert f"dateadd(day, -{lookback.removesuffix(' days')}, {{{{ as_of() }}}})" in text, script


def test_no_window_counts_from_the_model_itself():
    assert not [name for name, text in MODELS.items() if "{{ this }}" in text]
