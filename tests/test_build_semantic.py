import shutil

import build_semantic
import pytest
from build_semantic import OUT, main, render
from kb import BIGQUERY, KB


@pytest.fixture
def kb(tmp_path):
    root = tmp_path / "kb"
    shutil.copytree(KB, root)
    for path in (root / "kitchen_ops" / "metrics").glob("*.md"):
        if path.stem not in ("orders", "on_time_rate"):
            path.unlink()
    return root


def edit(root, name, old, new):
    path = root / "kitchen_ops" / "metrics" / f"{name}.md"
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")


def test_the_view_names_each_served_metric_with_its_synonyms_and_first_sentence(kb):
    text = render(kb)
    assert "agg_kitchen_daily.orders as sum(agg_kitchen_daily.orders)" in text
    assert "agg_kitchen_daily.on_time_rate as sum(agg_kitchen_daily.on_time_orders) / nullif(sum(agg_kitchen_daily.completed_orders), 0)" in text
    assert "with synonyms = ('order volume', 'orders placed', 'order count')" in text
    assert "with synonyms = ('on-time delivery', 'delivery sla', 'on time')" in text
    assert "comment = 'The on-time delivery rate is the share of completed orders dropped off within 35 minutes of the order time.'" in text


def test_an_atom_without_serve_is_left_out(kb):
    edit(kb, "orders", "serve: semantic\n", "")
    text = render(kb)
    assert "on_time_rate" in text and "order volume" not in text


def test_two_calls_give_the_same_text(kb):
    assert render(kb) == render(kb)


def test_a_changed_numerator_changes_the_text(kb):
    before = render(kb)
    edit(kb, "on_time_rate", "numerator: sum(on_time_orders)", "numerator: sum(completed_orders)")
    assert render(kb) != before


@pytest.mark.parametrize("old, new", [("type: additive", "type: median"), ("type: additive", "type: snapshot"),
                                      ("filters: [\"kitchen_id = 'all'\"", "filters: [\"kitchen_id = 'K01'\"")])
def test_an_atom_the_tool_cannot_express_is_named(kb, old, new):
    edit(kb, "orders", old, new)
    with pytest.raises(ValueError, match="orders"):
        render(kb)


def test_a_quote_in_a_definition_is_doubled(kb):
    edit(kb, "orders", "Orders counts every order placed", "Orders counts a kitchen's every order placed")
    assert "Orders counts a kitchen''s every order placed" in render(kb)


def test_the_daily_table_is_read_without_its_total_rows():
    text = render(KB)
    daily = text[text.index("agg_kitchen_daily as ("):text.index("agg_kitchen_target_monthly as")]
    assert "where kitchen_id != 'all' and platform != 'all'" in daily
    assert text.count("'all'") == 2


def test_the_view_runs_with_the_rights_of_the_caller_and_holds_no_phone():
    text = render(KB)
    assert text.startswith("create or replace semantic view ANALYTICS.SEMANTIC.KITCHEN_REVENUE\n")
    assert text.endswith("execute as caller;\n")
    assert "customer_" not in text and "fct_orders" not in text.lower() and not BIGQUERY.search(text)


def test_check_returns_1_on_a_stale_file_and_0_on_a_fresh_one(kb, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(build_semantic, "KB", kb)
    monkeypatch.setattr(build_semantic, "OUT", tmp_path / "view.sql")
    assert main([]) == 0
    assert main(["--check"]) == 0
    edit(kb, "orders", "numerator: sum(orders)", "numerator: sum(completed_orders)")
    capsys.readouterr()
    stored = (tmp_path / "view.sql").read_text(encoding="utf-8")
    assert main(["--check"]) == 1
    assert "snowflake/semantic/kitchen_revenue.sql is not what the KB generates; run make semantic and commit the file" in capsys.readouterr().out
    assert (tmp_path / "view.sql").read_text(encoding="utf-8") == stored


def test_the_committed_file_is_what_the_kb_generates():
    assert OUT.read_text(encoding="utf-8") == render(KB)
