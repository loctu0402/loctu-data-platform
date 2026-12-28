from contextlib import nullcontext

import apply_semantic
from build_semantic import OUT


def test_the_committed_view_runs_as_one_statement_of_the_role_that_owns_its_schema(monkeypatch, capsys):
    roles, asked = [], []
    monkeypatch.setattr(apply_semantic.sf, "connect", lambda role: roles.append(role) or nullcontext("connection"))
    monkeypatch.setattr(apply_semantic.sf, "scalar", lambda conn, sql: asked.append(sql))
    assert apply_semantic.main([]) == 0
    assert roles == ["PLATFORM_TRANSFORMER"] and asked == [OUT.read_text(encoding="utf-8")]
    assert asked[0].startswith("create or replace semantic view ANALYTICS.SEMANTIC.KITCHEN_REVENUE\n") and asked[0].count(";") == 1
    assert capsys.readouterr().out == "snowflake/semantic/kitchen_revenue.sql is applied\n"
