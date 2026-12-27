import json

import pytest

import migration_gate
import parity

DOMAINS = {"fct_orders": "kitchen_ops", "fct_savings_daily": "savings"}
LINE = {"table": "fct_orders", "measure": "_rows", "left": 10, "right": 11}


@pytest.fixture
def stand_in(tmp_path, monkeypatch):
    def measured(problems=(), tables=7):
        monkeypatch.setattr(parity, "measure", lambda layer, as_of: {
            "tables": tables, "lines": [LINE], "problems": list(problems), "domains": parity.by_domain(problems, DOMAINS)})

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


def write_day(folder, name, problems=()):
    (folder / "daily").mkdir(exist_ok=True)
    layers = {"raw": {"domains": parity.by_domain(problems, DOMAINS)}}
    (folder / "daily" / f"{name}.json").write_text(json.dumps({"layers": layers}), encoding="utf-8")


def daily_files(folder):
    return sorted(path.name for path in folder.glob("daily/*"))


def test_a_gate_is_not_measured_while_the_one_below_is_open(tmp_path, capsys, stand_in):
    assert run_gate("layered") == 2 and "one_to_one has no result file" in capsys.readouterr().out
    stand_in(problems=["fct_orders._rows: 10 against 11", "fct_orders._keys: 10 against 11"])
    write_result(tmp_path, "raw", problems=[])
    assert run_gate("one_to_one") == 1
    assert run_gate("layered") == 2 and "one_to_one has 2 open lines" in capsys.readouterr().out
    assert not (tmp_path / "layered.json").exists()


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
    write_result(tmp_path, "layered", problems=[])
    assert run_gate("serving") == 2 and "gate serving not measured" in capsys.readouterr().out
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
