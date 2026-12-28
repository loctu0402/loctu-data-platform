import shutil

import build_glossary
import pytest
from build_glossary import OUT, main, render
from kb import KB, load_area


@pytest.fixture
def kb(tmp_path):
    root = tmp_path / "kb"
    shutil.copytree(KB, root)
    return root


def edit(path, old, new):
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")


def test_a_served_metric_brings_its_words_its_formula_and_the_text_of_its_gotchas(kb):
    text = render(kb)
    section = text[text.index("## On-time delivery rate"):text.index("## Orders")]
    assert "Name in the semantic view: `agg_kitchen_daily.on_time_rate`" in section
    assert "Synonyms: on-time delivery, delivery sla, on time" in section
    assert "The clock starts when the customer orders, not when the courier picks up" in section
    assert "The denominator is completed orders, summed over the same rows." in section
    assert "select" not in section and "nullif(sum(" not in section
    for gotcha in ("read-one-cube-row-per-cut", "rates-are-ratios-of-sums", "recent-days-can-restate"):
        atom = load_area("kitchen_ops", kb).gotchas[gotcha]
        for name in atom.sections():
            assert atom.section(name) in section


def test_the_metrics_stand_in_sorted_order_and_the_rules_come_last(kb):
    headings = [line for line in render(kb).splitlines() if line.startswith("## ")]
    assert headings == ["## Net revenue", "## On-time delivery rate", "## Orders", "## Revenue against target", "## Answering and refusal rules"]


def test_every_rule_of_the_knowledge_base_is_in_the_glossary(kb):
    rules = [line for line in (kb / "rules.md").read_text(encoding="utf-8").splitlines() if line[:1].isdigit()]
    assert len(rules) == 9
    assert render(kb).endswith("\n".join(rules) + "\n")


def test_an_atom_without_serve_is_left_out(kb):
    assert "Cancellation rate" not in render(kb)
    edit(kb / "kitchen_ops" / "metrics" / "orders.md", "serve: semantic\n", "")
    assert "## Orders" not in render(kb)


def test_two_calls_give_the_same_text(kb):
    assert render(kb) == render(kb)


def test_a_changed_gotcha_changes_the_text(kb):
    before = render(kb)
    edit(kb / "kitchen_ops" / "gotchas" / "recent-days-can-restate.md", "end the period four days before", "end the period five days before")
    assert render(kb) != before


def test_check_returns_1_on_a_stale_file_and_0_on_a_fresh_one(kb, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(build_glossary, "KB", kb)
    monkeypatch.setattr(build_glossary, "OUT", tmp_path / "references" / "glossary.md")
    assert main(["--check"]) == 1
    assert main([]) == 0
    assert main(["--check"]) == 0
    edit(kb / "rules.md", "Never average a daily rate.", "Never average a rate.")
    stored = build_glossary.OUT.read_text(encoding="utf-8")
    capsys.readouterr()
    assert main(["--check"]) == 1
    assert capsys.readouterr().out == "plugin/kitchen-analytics/references/glossary.md is not what the KB generates; run make glossary and commit the file\n"
    assert build_glossary.OUT.read_text(encoding="utf-8") == stored


def test_the_committed_file_is_what_the_kb_generates():
    assert OUT.read_text(encoding="utf-8") == render(KB)
