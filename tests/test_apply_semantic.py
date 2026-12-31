from contextlib import nullcontext

import apply_semantic
from build_semantic import OUT


def test_each_committed_view_runs_as_one_statement_of_the_role_that_owns_the_schema(monkeypatch, capsys):
    roles, asked = [], []
    monkeypatch.setattr(apply_semantic.sf, "connect", lambda role: roles.append(role) or nullcontext("connection"))
    monkeypatch.setattr(apply_semantic.sf, "scalar", lambda conn, sql: asked.append(sql))
    assert apply_semantic.main([]) == 0
    assert roles == ["PLATFORM_TRANSFORMER"] and asked == [(OUT / name).read_text(encoding="utf-8") for name in ("load_health.sql", "kitchen_revenue.sql")]
    assert [sql.split("\n")[0] for sql in asked] == [
        "create or replace semantic view ANALYTICS.SEMANTIC.LOAD_HEALTH", "create or replace semantic view ANALYTICS.SEMANTIC.KITCHEN_REVENUE"]
    assert [sql.count(";") for sql in asked] == [1, 1]
    assert capsys.readouterr().out == "snowflake/semantic/load_health.sql is applied\nsnowflake/semantic/kitchen_revenue.sql is applied\n"
