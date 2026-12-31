import build_semantic
import check_semantic
import pandas as pd
import pytest
from check_semantic import problems


def test_a_value_that_differs_is_a_problem():
    assert problems([("net_revenue", 100.0, 100.4), ("orders", 10.0, 11.0), ("on_time_rate", 0.9312, 0.9313)]) == [
        "net_revenue: semantic view 100.0 against gold 100.4", "orders: semantic view 10.0 against gold 11.0",
        "on_time_rate: semantic view 0.9312 against gold 0.9313"]


def test_equal_values_and_the_noise_of_adding_floats_are_not_a_problem():
    assert problems([("net_revenue", 0.1 + 0.2, 0.3), ("orders", 0.0, 0.0), ("on_time_rate", 0.9312, 0.9312)]) == []


def test_a_missing_value_is_a_problem_on_either_side():
    nan = float("nan")
    assert problems([("orders", nan, 5.0), ("net_revenue", 5.0, nan)]) == [
        "orders: semantic view nan against gold 5.0", "net_revenue: semantic view 5.0 against gold nan"]


@pytest.fixture
def asked(monkeypatch):
    queries = []

    def frame(conn, sql):
        queries.append(sql)
        names = ["days_not_ok", "net_revenue", "on_time_rate", "orders", "revenue_vs_target"]
        return pd.DataFrame({name: [2.0 if "SEMANTIC" in sql and name == "orders" else 1.0] for name in names})

    monkeypatch.setattr(check_semantic.sf, "connect", lambda: None)
    monkeypatch.setattr(check_semantic.sf, "frame", frame)
    return queries


def test_main_asks_each_view_once_and_each_gold_table_once_for_the_month_of_the_as_of(asked, capsys):
    assert check_semantic.main(["--as-of", "2026-12-10"]) == 1
    assert capsys.readouterr().out == "  - orders: semantic view 2.0 against gold 1.0\nsemantic: 5 metrics compared for 2026-12-01 to 2026-12-10; 1 problems\n"
    health_view, view, daily, monthly, health = asked
    assert "agg(agg_load_health_daily.days_not_ok) as days_not_ok from ANALYTICS.SEMANTIC.LOAD_HEALTH where dim_date.date_day between" in health_view
    assert "from ANALYTICS.SEMANTIC.KITCHEN_REVENUE" in view and view.count("agg(") == 4
    assert "where dim_date.date_day between date '2026-12-01' and date '2026-12-10'" in view
    assert "from ANALYTICS.GOLD.agg_kitchen_daily" in daily and "kitchen_id = 'all' and platform = 'all'" in daily
    assert "date_day between date '2026-12-01' and date '2026-12-10'" in daily
    assert "from ANALYTICS.GOLD.agg_kitchen_target_monthly" in monthly and "month between" in monthly
    assert health == ("select sum(days_not_ok) as days_not_ok from ANALYTICS.GOLD.agg_load_health_daily "
                      "where date_day between date '2026-12-01' and date '2026-12-10'")


def test_main_stops_before_any_query_when_the_view_is_stale(asked, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(build_semantic, "OUT", tmp_path / "semantic")
    assert check_semantic.main(["--as-of", "2026-12-10"]) == 1
    assert asked == [] and "is not what the KB generates" in capsys.readouterr().out


def test_main_needs_the_as_of():
    with pytest.raises(SystemExit):
        check_semantic.main([])
