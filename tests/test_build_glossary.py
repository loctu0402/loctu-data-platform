import shutil

import build_glossary
import pytest
from build_glossary import OUT, main, problems, render
from kb import KB, ROOT, load_area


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
    assert "Semantic view: `ANALYTICS.SEMANTIC.KITCHEN_REVENUE`" in section
    assert "Name in the view: `agg_kitchen_daily.on_time_rate`" in section
    assert "Load sources: kitchen_orders, kitchen_deliveries" in section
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
    assert headings == ["## Short and missing days", "## Net revenue", "## On-time delivery rate", "## Orders", "## Revenue against target", "## Answering and refusal rules"]


def test_the_words_after_the_sql_of_a_formula_are_kept(kb):
    section = render(kb).partition("## Net revenue")[2]
    assert "The default answer covers every kitchen and platform" in section
    assert "```" not in section


def test_the_rules_are_word_for_word_under_a_sentence_for_the_reader_of_the_plugin(kb):
    rules = (kb / "rules.md").read_text(encoding="utf-8").partition("\n1. ")[2]
    assert "\n10. " in rules
    above, _, below = render(kb).partition("## Answering and refusal rules\n\n")[2].partition("\n\n1. ")
    assert below == rules
    assert "the semantic views stand in place of the `gold` tables, the sections above in place of the metric atoms" in above


def test_a_rule_that_wraps_keeps_its_second_line(kb):
    edit(kb / "rules.md", "Never average a daily rate.", "Never average\n   a daily rate.")
    assert "Never average\n   a daily rate." in render(kb)


def test_a_gotcha_linked_by_an_anchor_is_followed(kb):
    before = render(kb)
    edit(kb / "kitchen_ops" / "metrics" / "orders.md", "read-one-cube-row-per-cut.md)", "read-one-cube-row-per-cut.md#the-trap)")
    assert render(kb) == before


@pytest.mark.parametrize("target", ["https://example.com/trap.md", '../gotchas/read-one-cube-row-per-cut.md "The trap"', "../gotchas/gone.md"])
def test_a_gotcha_link_the_tool_cannot_follow_is_named(kb, monkeypatch, capsys, target):
    edit(kb / "kitchen_ops" / "metrics" / "orders.md", "../gotchas/read-one-cube-row-per-cut.md", target)
    named = f"orders links to {target} under Gotchas, which the glossary cannot follow"
    assert problems(kb) == [named]
    monkeypatch.setattr(build_glossary, "KB", kb)
    assert main([]) == 1
    assert capsys.readouterr().out == named + "\n"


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


def test_an_answer_names_its_tables_and_filters():
    rule = ("3. Every answer names the metric, the period, the denominator for any rate, the date the data runs through, "
            "the tables it read and the filters it applied.")
    assert rule in (KB / "rules.md").read_text(encoding="utf-8").splitlines()
    assert rule in OUT.read_text(encoding="utf-8").splitlines()


@pytest.mark.parametrize("skill, start", [
    ("plugin/kitchen-analytics/skills/ask-for-a-number/SKILL.md", "## Reply"),
    ("plugin/kitchen-analytics/skills/find-the-driver/SKILL.md", "## Reply"),
    (".claude/skills/answer-from-kb/SKILL.md", "4. Reply"),
])
def test_a_skill_that_answers_asks_for_the_same_six_things(skill, start):
    reply = (ROOT / skill).read_text(encoding="utf-8").partition(f"\n{start}")[2]
    for part in ("metric", "period", "denominator", "the data runs through", "the tables", "the filters"):
        assert part in reply


def test_the_weekly_report_has_a_place_for_the_same_six_things():
    template = (ROOT / "plugin/kitchen-analytics/templates/weekly-report.md").read_text(encoding="utf-8")
    for part in ("week of <Monday> to <Sunday>", "Data runs through <day>.", "Read from <tables of the view>, with <filters>.",
                 "| Net revenue |", "share of completed orders", "<share> of the target"):
        assert part in template


WARNING = "Name every short or missing day with its source and say that the number may be understated."


def test_the_rules_ask_for_load_health_before_a_number():
    for path in (KB / "rules.md", OUT):
        [rule] = [line for line in path.read_text(encoding="utf-8").splitlines() if line.startswith("10. ")]
        for part in ("Before you give a number, read load health", "`agg_load_health_daily`", "load sources", WARNING, "public holiday", "first day of a source"):
            assert part in rule


@pytest.mark.parametrize("skill", [
    "plugin/kitchen-analytics/skills/ask-for-a-number/SKILL.md",
    "plugin/kitchen-analytics/skills/find-the-driver/SKILL.md",
    "plugin/kitchen-analytics/skills/weekly-report/SKILL.md",
    ".claude/skills/answer-from-kb/SKILL.md",
])
def test_every_skill_reads_load_health_and_warns(skill):
    text = (ROOT / skill).read_text(encoding="utf-8")
    for part in ("load health", "short or missing day", "may be understated", "public holiday", "first day"):
        assert part in text


def test_the_weekly_report_has_a_place_for_the_days_that_are_not_ok():
    template = (ROOT / "plugin/kitchen-analytics/templates/weekly-report.md").read_text(encoding="utf-8")
    assert "short or missing day" in template and "may be understated" in template
