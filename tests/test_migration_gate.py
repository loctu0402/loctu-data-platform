import json
from datetime import date

import pytest

import migration_gate
import parity

DOMAINS = {"fct_orders": "kitchen_ops", "fct_savings_daily": "savings"}
LINE = {"table": "fct_orders", "measure": "_rows", "left": 10, "right": 11}


@pytest.fixture
def stand_in(tmp_path, monkeypatch):
    def measured(problems=(), tables=7, line=LINE, data_through=None):
        monkeypatch.setattr(parity, "measure", lambda layer, as_of: {
            "tables": tables, "lines": [line], "problems": list(problems), "domains": parity.by_domain(problems, DOMAINS), "target_only": {},
            "data_through": data_through})

    names = {row[side] for row in parity.load_config(parity.CONFIG) if row["layer"] in ("one_to_one", "layered") for side in ("legacy_table", "target_model")}
    monkeypatch.setattr(parity, "models", lambda: dict.fromkeys(names))
    monkeypatch.setattr(parity, "RESULTS", tmp_path)
    monkeypatch.setenv("PLATFORM_COMMIT", "abc1234")
    measured()
    return measured


def run_gate(gate):
    return migration_gate.main(["--gate", gate, "--as-of", "2026-12-01"])


def run_day(*flags):
    return parity.main(["--as-of", "2026-12-01", *flags])


def write_result(folder, gate, problems):
    (folder / f"{gate}.json").write_text(json.dumps({"problems": problems}), encoding="utf-8")


def write_day(folder, name, problems=(), layers=("raw", "one_to_one", "layered")):
    (folder / "daily").mkdir(exist_ok=True)
    results = {layer: {"domains": parity.by_domain(problems if layer == layers[-1] else [], DOMAINS)} for layer in layers}
    (folder / "daily" / f"{name}.json").write_text(json.dumps({"layers": results}), encoding="utf-8")


def daily_files(folder):
    return sorted(path.name for path in folder.glob("daily/*"))


def test_a_gate_is_not_measured_while_the_one_below_is_open(tmp_path, capsys, stand_in):
    assert run_gate("layered") == 2 and "one_to_one has no result file" in capsys.readouterr().out
    stand_in(problems=["fct_orders._rows: 10 against 11", "fct_orders._keys: 10 against 11"])
    write_result(tmp_path, "raw", problems=[])
    assert run_gate("one_to_one") == 1
    assert run_gate("layered") == 2 and "one_to_one has 2 open lines" in capsys.readouterr().out
    assert not (tmp_path / "layered.json").exists()


def test_a_gate_is_not_measured_while_any_gate_below_is_open(tmp_path, capsys, stand_in):
    write_result(tmp_path, "raw", problems=["bronze_kitchen.orders._keys: 10 against 11"])
    write_result(tmp_path, "one_to_one", problems=[])
    assert run_gate("layered") == 2
    assert capsys.readouterr().out == "gate layered not measured: raw has 1 open lines\n"
    assert not (tmp_path / "layered.json").exists()


def test_a_model_missing_from_the_manifest_stops_the_run_before_any_query(tmp_path, capsys, stand_in, monkeypatch):
    monkeypatch.setattr(parity, "models", lambda: dict.fromkeys(
        row["target_model"] for row in parity.load_config(parity.CONFIG) if row["layer"] in ("one_to_one", "layered")
        and row["target_model"] != "one_to_one__fct_orders"))
    monkeypatch.setattr(parity, "measure", lambda layer, as_of: pytest.fail("a query was sent"))
    write_result(tmp_path, "raw", problems=[])
    assert run_gate("one_to_one") == 2
    assert capsys.readouterr().out == "gate one_to_one not measured: the dbt manifest has no one_to_one__fct_orders\n"
    write_result(tmp_path, "one_to_one", problems=[])
    assert run_gate("layered") == 2 and "the dbt manifest has no one_to_one__fct_orders" in capsys.readouterr().out
    assert run_day() == 2
    assert capsys.readouterr().out == "day 2026-12-01 not measured: the dbt manifest has no one_to_one__fct_orders\n"
    assert daily_files(tmp_path) == []


@pytest.mark.parametrize("gate, table, name", [("raw", "bronze_kitchen.orders", "_keys"), ("one_to_one", "fct_orders", "_rows")])
def test_a_table_empty_on_both_sides_does_not_close_a_gate(tmp_path, capsys, stand_in, gate, table, name):
    write_result(tmp_path, "raw", problems=[])
    before = (tmp_path / "raw.json").read_bytes()
    stand_in(line={"table": table, "measure": name, "left": 0, "right": 0})
    assert run_gate(gate) == 2
    assert capsys.readouterr().out == f"gate {gate} not measured: {table} is empty on both sides\n"
    assert [path.name for path in tmp_path.iterdir()] == ["raw.json"] and (tmp_path / "raw.json").read_bytes() == before


def test_a_served_number_missing_on_both_sides_does_not_close_the_gate(tmp_path, capsys, stand_in):
    for gate in ("raw", "one_to_one", "layered"):
        write_result(tmp_path, gate, problems=[])
    churned = {"table": "report.churned_accounts", "measure": "value"}
    stand_in(line={**churned, "left": None, "right": None})
    assert run_gate("serving") == 2
    assert capsys.readouterr().out == "gate serving not measured: report.churned_accounts is empty on both sides\n"
    stand_in(line={**churned, "left": 0.0, "right": 0.0})
    assert run_gate("serving") == 0


def test_a_closed_gate_names_the_as_of_the_commit_and_both_values(tmp_path, capsys, stand_in):
    write_result(tmp_path, "raw", problems=[])
    assert run_gate("one_to_one") == 0
    result = json.loads((tmp_path / "one_to_one.json").read_text(encoding="utf-8"))
    assert set(result["_meta"]) == {"schema_version", "key", "as_of", "generated_at", "source", "commit"}
    assert (result["_meta"]["key"], result["_meta"]["as_of"], result["_meta"]["commit"]) == ("one_to_one", "2026-12-01", "abc1234")
    assert result["lines"] == [LINE]
    assert capsys.readouterr().out.splitlines()[-1] == "gate one_to_one: 7 tables, 0 open lines, closed for 2026-12-01 on abc1234"


def test_a_gate_with_nothing_to_measure_does_not_close(tmp_path, capsys, stand_in):
    stand_in(tables=0)
    for gate in ("raw", "one_to_one", "layered"):
        write_result(tmp_path, gate, problems=[])
    assert run_gate("serving") == 2
    assert capsys.readouterr().out == "gate serving not measured: migration/parity.yml has nothing to compare\n"
    assert not (tmp_path / "serving.json").exists()


def test_a_daily_file_is_never_overwritten(tmp_path, stand_in):
    write_result(tmp_path, "raw", problems=[])
    assert run_day() == 0
    first = (tmp_path / "daily" / "2026-12-01.json").read_bytes()
    stand_in(problems=["fct_orders._rows: 10 against 11"])
    assert run_day() == 2
    assert run_day("--rerun") == 1
    assert daily_files(tmp_path) == ["2026-12-01.json", "2026-12-01.r1.json"]
    assert (tmp_path / "daily" / "2026-12-01.json").read_bytes() == first


@pytest.mark.parametrize("layer, table, name, value", [
    ("raw", "bronze_kitchen.orders", "_keys", 0), ("one_to_one", "fct_orders", "_rows", 0), ("serving", "report.churned_accounts", "value", None)])
def test_a_day_that_is_empty_on_both_sides_is_not_measured(tmp_path, capsys, stand_in, layer, table, name, value):
    write_result(tmp_path, layer, problems=[])
    stand_in(line={"table": table, "measure": name, "left": value, "right": value})
    assert run_day() == 2
    assert capsys.readouterr().out == f"day 2026-12-01 not measured: in {layer}, {table} is empty on both sides\n"
    assert daily_files(tmp_path) == []


@pytest.mark.parametrize("side, name", [("left", "legacy"), ("right", "target")])
@pytest.mark.parametrize("latest, holds", [("2026-11-30", "data through 2026-11-30"), ("2026-12-02", "data through 2026-12-02"), (None, "no data")])
def test_a_side_that_does_not_end_on_the_as_of_is_not_measured(tmp_path, capsys, stand_in, side, name, latest, holds):
    write_result(tmp_path, "one_to_one", problems=[])
    before = (tmp_path / "one_to_one.json").read_bytes()
    as_of = {"left": "2026-12-01", "right": "2026-12-01"}
    stand_in(data_through={**as_of, side: latest})
    assert run_day() == 2
    assert capsys.readouterr().out == f"day 2026-12-01 not measured: in one_to_one, the {name} side holds {holds}\n"
    write_result(tmp_path, "raw", problems=[])
    assert run_gate("one_to_one") == 2
    assert capsys.readouterr().out == f"gate one_to_one not measured: the {name} side holds {holds}\n"
    assert daily_files(tmp_path) == [] and (tmp_path / "one_to_one.json").read_bytes() == before
    stand_in(data_through=as_of)
    assert run_day() == 0 and run_gate("one_to_one") == 0
    layers = json.loads((tmp_path / "daily" / "2026-12-01.json").read_text(encoding="utf-8"))["layers"]
    assert layers["one_to_one"]["data_through"] == as_of


def test_a_day_whose_commit_cannot_be_read_leaves_no_file(tmp_path, stand_in, monkeypatch):
    def git_files(*arguments):
        raise RuntimeError("not a git repository")

    write_result(tmp_path, "raw", problems=[])
    monkeypatch.delenv("PLATFORM_COMMIT")
    monkeypatch.setattr(parity, "git_files", git_files)
    with pytest.raises(RuntimeError):
        run_day()
    assert daily_files(tmp_path) == []
    monkeypatch.setenv("PLATFORM_COMMIT", "abc1234")
    assert run_day() == 0


def test_a_daily_file_holds_only_the_layers_whose_gate_is_closed(tmp_path, stand_in):
    assert run_day() == 2 and daily_files(tmp_path) == []
    write_result(tmp_path, "raw", problems=[])
    write_result(tmp_path, "one_to_one", problems=["fct_orders._rows: 10 against 11"])
    assert run_day() == 0
    result = json.loads((tmp_path / "daily" / "2026-12-01.json").read_text(encoding="utf-8"))
    assert list(result["layers"]) == ["raw"] and result["_meta"]["as_of"] == "2026-12-01"


def test_the_streak_counts_back_and_stops_at_a_problem_or_a_missing_day(tmp_path, capsys, stand_in):
    for day in range(1, 15):
        write_day(tmp_path, f"2026-12-{day:02}")
    streak = ["--streak", "--as-of", "2026-12-14"]
    assert parity.main(streak) == 0
    assert capsys.readouterr().out.splitlines() == ["kitchen_ops: 14 clean days in a row up to 2026-12-14", "savings: 14 clean days in a row up to 2026-12-14"]
    write_day(tmp_path, "2026-12-12", problems=["fct_savings_daily.aum_end: 1000.0 against 1006.0"])
    assert parity.main(streak) == 1
    assert capsys.readouterr().out.splitlines() == ["kitchen_ops: 14 clean days in a row up to 2026-12-14", "savings: 2 clean days in a row up to 2026-12-14"]
    write_day(tmp_path, "2026-12-12.r1")
    assert parity.main(streak) == 0
    (tmp_path / "daily" / "2026-12-14.json").unlink()
    assert parity.main(streak) == 1


def test_a_day_counts_only_when_raw_one_to_one_and_layered_were_compared(tmp_path, stand_in):
    last_day = date(2026, 12, 14)
    for day in range(1, 15):
        write_day(tmp_path, f"2026-12-{day:02}", layers=("raw",))
    assert parity.streaks(DOMAINS.values(), last_day) == {"kitchen_ops": 0, "savings": 0}
    write_day(tmp_path, "2026-12-14")
    write_day(tmp_path, "2026-12-13", layers=("one_to_one", "layered"))
    assert parity.streaks(DOMAINS.values(), last_day) == {"kitchen_ops": 1, "savings": 1}
    write_day(tmp_path, "2026-12-14.r1", problems=["fct_orders.value: 1.0 against 2.0"], layers=("raw", "one_to_one", "layered", "serving"))
    assert parity.streaks(DOMAINS.values(), last_day) == {"kitchen_ops": 0, "savings": 1}
