import re
import shutil

import build_semantic
import duckdb
import pytest
from build_semantic import OUT, VIEWS, file_name, main, problems, render
from kb import BIGQUERY, KB, ROOT


@pytest.fixture
def kb(tmp_path):
    root = tmp_path / "kb"
    shutil.copytree(KB, root)
    for path in (root / "kitchen_ops" / "metrics").glob("*.md"):
        if path.stem not in ("orders", "on_time_rate", "cancel_rate"):
            path.unlink()
    return root


def edit(root, name, old, new):
    path = root / "kitchen_ops" / "metrics" / f"{name}.md"
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")


def test_the_view_names_each_served_metric_with_its_synonyms_and_first_sentence(kb):
    text = render(kb, "kitchen_ops")
    assert "agg_kitchen_daily.orders as sum(agg_kitchen_daily.orders)" in text
    assert "agg_kitchen_daily.on_time_rate as (sum(agg_kitchen_daily.on_time_orders)) / nullif(sum(agg_kitchen_daily.completed_orders), 0)" in text
    assert "with synonyms = ('order volume', 'orders placed', 'order count')" in text
    assert "with synonyms = ('on-time delivery', 'delivery sla', 'on time')" in text
    assert "comment = 'The on-time delivery rate is the share of completed orders dropped off within 35 minutes of the order time.'" in text


def test_an_atom_without_serve_is_left_out(kb):
    edit(kb, "orders", "serve: semantic\n", "")
    text = render(kb, "kitchen_ops")
    assert "on_time_rate" in text and "order volume" not in text


def test_a_difference_in_a_numerator_is_taken_before_the_division(kb):
    edit(kb, "cancel_rate", "unit: share\n", "unit: share\nserve: semantic\n")
    formula = re.search(r"agg_kitchen_daily\.cancel_rate as (.+)", render(kb, "kitchen_ops"))[1]
    rows = "(values (60, 50), (40, 40)) as agg_kitchen_daily (orders, completed_orders)"
    assert duckdb.sql(f"select {formula} from {rows}").fetchone()[0] == pytest.approx(0.1)


def test_two_calls_give_the_same_text(kb):
    assert render(kb, "kitchen_ops") == render(kb, "kitchen_ops")


def test_a_changed_numerator_changes_the_text(kb):
    before = render(kb, "kitchen_ops")
    edit(kb, "on_time_rate", "numerator: sum(on_time_orders)", "numerator: sum(completed_orders)")
    assert render(kb, "kitchen_ops") != before


@pytest.mark.parametrize("old, new", [("type: additive", "type: median"), ("type: additive", "type: snapshot")])
def test_an_atom_the_tool_cannot_express_is_named(kb, old, new):
    edit(kb, "orders", old, new)
    with pytest.raises(ValueError, match="orders"):
        render(kb, "kitchen_ops")


@pytest.mark.parametrize("written, quoted", [("a kitchen's", "a kitchen''s"), ("a kitchen\\'s", "a kitchen\\\\''s")])
def test_a_quote_and_a_backslash_in_a_definition_are_doubled(kb, written, quoted):
    edit(kb, "orders", "Orders counts every order placed", f"Orders counts {written} every order placed")
    assert f"Orders counts {quoted} every order placed" in render(kb, "kitchen_ops")


def test_a_definition_without_a_full_stop_is_named(kb):
    path = kb / "kitchen_ops" / "metrics" / "orders.md"
    path.write_text(re.sub(r"(?s)(## Definition\n).*?(\n## )", r"\1Orders counts every order placed\n\2", path.read_text(encoding="utf-8")), encoding="utf-8")
    assert problems(kb) == ["orders has no sentence with a full stop under Definition"]


def test_a_filter_on_one_kitchen_is_named(kb):
    edit(kb, "on_time_rate", "serve: semantic\n", "")
    edit(kb, "orders", "kitchen_id = 'all'\"", "kitchen_id = 'K01'\"")
    assert problems(kb) == ["orders filters on kitchen_id = 'K01', which the semantic view cannot express"]


def test_two_metrics_of_one_model_with_other_filters_are_named(kb):
    edit(kb, "orders", """filters: ["kitchen_id = 'all'", "platform = 'all'"]""", """filters: ["kitchen_id = 'all'"]""")
    assert problems(kb) == ["orders and on_time_rate read agg_kitchen_daily with different filters, and the semantic view reads it once"]


def test_a_monthly_metric_says_that_a_day_filter_drops_the_month():
    text = render(KB, "kitchen_ops")
    assert text.count("One row is one month for one kitchen and one platform. A filter on a day after the first of the month leaves the whole month out.") == 1


def test_the_daily_table_is_read_without_its_total_rows():
    text = render(KB, "kitchen_ops")
    daily = text[text.index("agg_kitchen_daily as ("):text.index("agg_kitchen_target_monthly as")]
    assert "where kitchen_id != 'all' and platform != 'all'" in daily
    assert text.count("'all'") == 2


def test_the_view_runs_with_the_rights_of_the_caller_and_holds_no_phone():
    text = render(KB, "kitchen_ops")
    assert text.startswith("create or replace semantic view ANALYTICS.SEMANTIC.KITCHEN_REVENUE\n")
    assert text.endswith("execute as caller;\n")
    assert "customer_" not in text and "fct_orders" not in text.lower() and not BIGQUERY.search(text)


def test_the_view_of_load_health_offers_the_day_the_source_and_the_verdict_and_no_kitchen():
    text = render(KB, "data_health")
    assert text.startswith("create or replace semantic view ANALYTICS.SEMANTIC.LOAD_HEALTH\n") and text.endswith("execute as caller;\n")
    assert "agg_load_health_daily_to_dim_date as agg_load_health_daily (date_day) references dim_date (date_day)" in text
    dimensions = text[text.index("    dimensions ("):text.index("    metrics (")]
    own = re.findall(r"^        agg_load_health_daily\.(\w+) as", dimensions, re.M)
    assert own == ["load_source", "row_count", "typical_row_count", "load_status", "first_day"]
    assert "dim_date.is_holiday as dim_date.is_holiday" in dimensions
    assert "agg_load_health_daily.days_not_ok as sum(agg_load_health_daily.days_not_ok)" in text
    assert "kitchen" not in text.replace("kitchen_orders", "").replace("kitchen_deliveries", "")


def test_a_served_metric_of_an_area_without_a_view_is_named(kb):
    path = kb / "savings" / "metrics" / "net_flow.md"
    path.write_text(path.read_text(encoding="utf-8").replace("unit: currency\n", "unit: currency\nserve: semantic\n"), encoding="utf-8")
    assert problems(kb) == ["net_flow is in kb/savings, and no semantic view serves that area"]


def test_check_returns_1_on_a_stale_file_and_0_on_a_fresh_one(kb, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(build_semantic, "KB", kb)
    monkeypatch.setattr(build_semantic, "OUT", tmp_path / "semantic")
    assert main([]) == 0
    assert sorted(path.name for path in (tmp_path / "semantic").iterdir()) == ["kitchen_revenue.sql", "load_health.sql"]
    assert main(["--check"]) == 0
    edit(kb, "orders", "numerator: sum(orders)", "numerator: sum(completed_orders)")
    capsys.readouterr()
    view = tmp_path / "semantic" / "kitchen_revenue.sql"
    stored = view.read_text(encoding="utf-8")
    assert main(["--check"]) == 1
    assert capsys.readouterr().out == "snowflake/semantic/kitchen_revenue.sql is not what the KB generates; run make semantic and commit the file\n"
    assert view.read_text(encoding="utf-8") == stored


@pytest.mark.parametrize("area", VIEWS)
def test_the_committed_file_is_what_the_kb_generates(area):
    assert (OUT / file_name(area)).read_text(encoding="utf-8") == render(KB, area)


def test_no_other_view_file_is_committed():
    assert OUT == ROOT / "snowflake" / "semantic"
    assert sorted(path.name for path in OUT.iterdir()) == sorted(map(file_name, VIEWS))
