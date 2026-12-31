import json
import shutil

import build_glossary
import build_manifest
import build_semantic
import gate
import pytest
import yaml
from build_manifest import OUT, main, render
from detect import plan
from kb import GOLDEN, KB, area_names


@pytest.fixture
def kb(tmp_path):
    root = tmp_path / "kb"
    shutil.copytree(KB, root)
    return root


@pytest.fixture
def golden(tmp_path):
    root = tmp_path / "golden"
    shutil.copytree(GOLDEN, root)
    return root


def edit(path, old, new):
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")


def entries(kb_root, golden=GOLDEN):
    return yaml.safe_load(render(kb_root, golden))


def generated(kb_root):
    views = {f"snowflake/semantic/{build_semantic.file_name(area)}": build_semantic.render(kb_root, area) for area in build_semantic.VIEWS}
    return {**views, build_glossary.NAME: build_glossary.render(kb_root)}


def test_the_committed_file_is_what_the_kb_generates():
    assert OUT.read_text(encoding="utf-8") == render(KB)


def test_two_calls_give_the_same_text_wherever_the_kb_stands(kb):
    text = render(KB)
    assert render(KB) == text and render(kb) == text


def test_every_file_of_an_area_and_the_rules_appear_once():
    lines = OUT.read_text(encoding="utf-8").splitlines()
    files = [path for area in area_names() for path in (KB / area).rglob("*.md")] + [KB / "rules.md"]
    assert sorted(line for line in lines if line.startswith("kb/")) == sorted(f"kb/{path.relative_to(KB).as_posix()}:" for path in files)


def test_links_to_and_linked_from_mirror_each_other():
    atoms = entries(KB)
    links = {(path, target) for path, atom in atoms.items() for target in atom["links_to"]}
    assert ("kb/kitchen_ops/metrics/orders.md", "kb/kitchen_ops/gotchas/read-one-cube-row-per-cut.md") in links
    assert ("kb/data_health/index.md", "kb/savings/index.md") in links
    assert links == {(source, path) for path, atom in atoms.items() for source in atom["linked_from"]}


def test_a_metric_and_a_table_name_what_they_read_and_what_tests_them():
    atoms = entries(KB)
    orders, dim_date = atoms["kb/kitchen_ops/metrics/orders.md"], atoms["kb/kitchen_ops/tables/dim_date.md"]
    assert (orders["kind"], orders["area"], orders["model"], orders["served"]) == ("metric", "kitchen_ops", "agg_kitchen_daily", True)
    assert orders["columns"] == ["date_day", "kitchen_id", "orders", "platform"] and orders["golden_cases"] == ["K01", "K02", "K03"]
    assert not atoms["kb/savings/metrics/balance.md"]["served"]
    assert atoms["kb/kitchen_ops/tables/agg_kitchen_daily.md"]["load_sources"] == ["kitchen_deliveries", "kitchen_orders"]
    assert dim_date["load_sources"] == "none"


def test_every_golden_case_is_named_and_a_refusal_stands_at_the_index():
    atoms = entries(KB)
    named = {case_id for atom in atoms.values() for case_id in atom.get("golden_cases", [])}
    assert named == {path.stem for path in GOLDEN.rglob("*.yaml")}
    assert atoms["kb/market/index.md"]["golden_cases"] == ["M01"]


def test_a_new_golden_case_changes_the_metric_and_every_table_it_reads(kb, golden):
    before = entries(kb, golden)
    case = (golden / "kitchen_ops" / "K01.yaml").read_text(encoding="utf-8").replace("id: K01", "id: K99")
    (golden / "kitchen_ops" / "K99.yaml").write_text(case.replace("where", "inner join {gold}.dim_date using (date_day) where", 1), encoding="utf-8")
    after = entries(kb, golden)
    assert {path for path in after if after[path] != before[path]} == {
        "kb/kitchen_ops/metrics/orders.md", "kb/kitchen_ops/tables/agg_kitchen_daily.md", "kb/kitchen_ops/tables/dim_date.md"}
    assert "K99" in after["kb/kitchen_ops/metrics/orders.md"]["golden_cases"]


@pytest.mark.parametrize("text", ["", "id: K99\n", "id: K99\nrubric:\n  metric: gone\nexpected_sql: select 1 from {gold}.gone\n"])
def test_a_broken_golden_case_is_left_to_the_eval_round(kb, golden, text):
    before = render(kb, golden)
    (golden / "kitchen_ops" / "K99.yaml").write_text(text, encoding="utf-8")
    assert render(kb, golden) == before


def test_feeds_names_the_generated_files_that_a_change_to_the_atom_moves(kb):
    before = generated(kb)
    for path, atom in entries(kb).items():
        file = kb.parent / path
        text = file.read_text(encoding="utf-8")
        changed = text.replace("synonyms: [", "synonyms: [a new word, ").replace("load_sources: [", "load_sources: [a_new_source, ")
        changed = changed.replace("| date | ", "| date | New: ").replace("| varchar | ", "| varchar | New: ")
        file.write_text(changed + ("\nA new line.\n" if atom["kind"] in ("gotcha", "rules") else ""), encoding="utf-8")
        after = generated(kb)
        assert [name for name in sorted(after) if after[name] != before[name]] == atom["feeds"], path
        file.write_text(text, encoding="utf-8")


def test_check_returns_1_on_a_stale_file_and_0_on_a_fresh_one(kb, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(build_manifest, "KB", kb)
    monkeypatch.setattr(build_manifest, "OUT", tmp_path / "manifest.yml")
    assert main([]) == 0
    assert main(["--check"]) == 0
    edit(kb / "savings" / "metrics" / "balance.md", "columns: [date_day, aum_end]", "columns: [date_day, aum_end, interest_amount]")
    capsys.readouterr()
    assert main(["--check"]) == 1
    assert capsys.readouterr().out == "kb/manifest.yml is not what the KB generates; run make manifest and commit the file\n"


@pytest.mark.parametrize("path", ["kb/savings/metrics/balance.md", "kb/rules.md", "kb/manifest.yml", "evals/golden/savings/S01.yaml"])
def test_the_gate_round_of_a_changed_input_fails_on_a_stale_manifest(path, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(build_manifest, "OUT", tmp_path / "manifest.yml")
    routed = plan([path])
    assert routed["rounds"]["gate"]
    (tmp_path / "plan.json").write_text(json.dumps(routed), encoding="utf-8")
    assert gate.main(["--plan", str(tmp_path / "plan.json")]) == 1
    assert "  - kb/manifest.yml is not what the KB generates; run make manifest and commit the file" in capsys.readouterr().out


def test_the_gate_round_prints_a_problem_once_when_two_generated_files_share_it(monkeypatch, capsys):
    monkeypatch.setattr(gate, "semantic_problems", lambda kb_root: ["orders has no sentence"])
    monkeypatch.setattr(gate, "manifest_problems", lambda kb_root: ["orders has no sentence"])
    monkeypatch.setattr(gate, "models", lambda manifest: {})
    monkeypatch.setattr(gate, "contract_problems", lambda models_, areas: [])
    assert gate.main([]) == 1
    assert capsys.readouterr().out.count("orders has no sentence") == 1
