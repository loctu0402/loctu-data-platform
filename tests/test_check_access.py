import json

import check_access
import pytest
from check_access import checks, model_problems


def test_checks_report_each_broken_rule():
    fake = {
        "PLATFORM_ANALYST": lambda sql: ["0012345678"] if "customer_phone" in sql else [],
        "PLATFORM_PII_READER": lambda sql: ["0012345678"],
        "PLATFORM_KITCHEN_PARTNER": lambda sql: ["K03", "K01"] if "kitchen_id" in sql else ["*******678"],
    }
    problems = checks(fake)
    assert any("PLATFORM_ANALYST reads an unmasked phone" in p for p in problems)
    assert any("PLATFORM_KITCHEN_PARTNER reads kitchens ['K01', 'K03']" in p for p in problems)
    assert any("PLATFORM_KITCHEN_PARTNER can read savings" in p for p in problems)
    assert "0012345678" not in " ".join(problems)


def refuse(sql):
    raise RuntimeError("Object 'ANALYTICS.GOLD.FCT_SAVINGS_DAILY' does not exist or not authorized.")


def partner(sql):
    if "fct_savings_daily" in sql:
        return refuse(sql)
    return ["K03"] if "kitchen_id" in sql else ["*******001"]


HOLDS = {
    "PLATFORM_ANALYST": lambda sql: ["*******678"],
    "PLATFORM_PII_READER": lambda sql: ["0012345678"],
    "PLATFORM_KITCHEN_PARTNER": partner,
}


def test_checks_are_quiet_when_every_rule_holds():
    assert checks(HOLDS) == []


def test_a_pii_reader_who_sees_stars_is_a_problem():
    assert checks({**HOLDS, "PLATFORM_PII_READER": lambda sql: ["*******678"]}) == ["PLATFORM_PII_READER reads a masked phone"]


def test_a_partner_who_reads_a_phone_in_full_is_a_problem():
    def unmasked(sql):
        return ["0012345001"] if "customer_phone" in sql else partner(sql)

    assert checks({**HOLDS, "PLATFORM_KITCHEN_PARTNER": unmasked}) == ["PLATFORM_KITCHEN_PARTNER reads an unmasked phone"]


def test_a_missing_savings_table_is_not_a_refusal():
    def without_savings(sql):
        return refuse(sql) if "fct_savings_daily" in sql else ["*******678"]

    [problem] = checks({**HOLDS, "PLATFORM_ANALYST": without_savings})
    assert problem.startswith("PLATFORM_ANALYST cannot read savings, so the refusal of the partner proves nothing: Object")


def test_a_role_that_reaches_a_model_is_a_problem():
    def analyst(sql):
        return ["CLAUDE-SONNET-4-6"] if "base models" in sql else ["All"]

    def closed(sql):
        return [] if "base models" in sql else ["None"]

    assert model_problems({"PLATFORM_ANALYST": analyst, "PLATFORM_PII_READER": closed}) == [
        "PLATFORM_ANALYST may use 1 Cortex models, so it can run an agent on the account's bill",
        "PLATFORM_ANALYST reads CORTEX_MODELS_ALLOWLIST as All, not None"]


def test_a_role_that_sees_nothing_does_not_prove_the_limit():
    assert model_problems({"PLATFORM_ANALYST": lambda sql: []}) == [
        "PLATFORM_ANALYST cannot read CORTEX_MODELS_ALLOWLIST, so the limit on Cortex models is not proven"]


def test_a_table_without_a_phone_proves_nothing():
    problems = checks({**HOLDS, "PLATFORM_ANALYST": lambda sql: [], "PLATFORM_PII_READER": lambda sql: []})
    assert problems == ["PLATFORM_ANALYST finds no phone in fct_orders, so the mask is not proven",
                        "PLATFORM_PII_READER finds no phone in fct_orders, so the mask is not proven"]


def test_an_error_that_is_not_a_refusal_stops_the_check():
    def broken(sql):
        if "fct_savings_daily" not in sql:
            return partner(sql)
        raise RuntimeError("Statement reached its statement or warehouse timeout")

    with pytest.raises(RuntimeError, match="timeout"):
        checks({**HOLDS, "PLATFORM_KITCHEN_PARTNER": broken})


@pytest.mark.parametrize("target, gold", [("prod", "ANALYTICS.gold"), ("staging", "ANALYTICS_STAGING.analytics_gold")])
def test_over_sql_each_role_has_its_own_connection_and_the_warehouse_for_people(monkeypatch, capsys, target, gold):
    statements = []

    class Cursor:
        def __init__(self, role):
            self.role = role

        def execute(self, sql):
            statements.append((self.role, sql))
            self.sql = sql
            return self

        def fetchall(self):
            if self.sql.startswith("show"):
                return [("None",)] if "CORTEX_MODELS_ALLOWLIST" in self.sql else []
            return [(value,) for value in HOLDS[self.role](self.sql)]

        def fetchone(self):
            return None

    class Connection:
        def __init__(self, role):
            self.role = role

        def cursor(self):
            return Cursor(self.role)

    monkeypatch.delenv("DW_DATABASE", raising=False)
    monkeypatch.setattr(check_access.sf, "connect", Connection)
    assert check_access.main(["--target", target]) == 0
    assert capsys.readouterr().out == "access rules hold for 3 roles\n"
    assert [role for role, sql in statements if sql == "use warehouse PLATFORM_MCP_WH"] == list(HOLDS)
    reads = [sql for _, sql in statements if sql.startswith("select")]
    assert len(reads) == 7 and all(f"from {gold}." in sql for sql in reads)


def test_main_returns_1_on_a_problem(monkeypatch, capsys):
    monkeypatch.setattr(check_access, "sql_reader", lambda role, gold: (lambda sql: ["0012345678"]))
    assert check_access.main([]) == 1
    assert "  - PLATFORM_ANALYST reads an unmasked phone" in capsys.readouterr().out


def answer(result, stream=True):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "result": result})
    text = f": keep-alive\n\ndata: {body}\n\n" if stream else body

    class Response:
        def raise_for_status(self):
            pass

    Response.text = text
    return Response()


SQL_TOOL = {"name": "run_sql", "inputSchema": {"type": "object", "properties": {"statement": {"type": "string"}}}}


def server(monkeypatch, tools=(SQL_TOOL,), result=None):
    posts = []

    def post(url, headers, json, timeout):
        posts.append((url, headers, json))
        return answer({"tools": list(tools)}, stream=False) if json["method"] == "tools/list" else answer(result)

    monkeypatch.setattr(check_access.requests, "post", post)
    monkeypatch.setenv("SNOWFLAKE_ACCOUNT", "my_org-account")
    monkeypatch.setenv("MCP_TOKEN_ANALYST", "stand-in")
    return posts


def text_result(value, error=False):
    return {"content": [{"type": "text", "text": value}], "isError": error}


def test_over_mcp_the_query_runs_with_the_token_of_the_person(monkeypatch):
    posts = server(monkeypatch, result=text_result(json.dumps({"result_set": {"data": [["*******678"], ["*******001"]]}})))
    read = check_access.mcp_reader("PLATFORM_ANALYST", "ANALYTICS.gold")
    assert read("select customer_phone from {gold}.fct_orders") == ["*******678", "*******001"]
    url, headers, call = posts[-1]
    assert url == "https://my-org-account.snowflakecomputing.com/api/v2/databases/ANALYTICS/schemas/SEMANTIC/mcp-servers/PLATFORM_MCP"
    assert headers["Authorization"] == "Bearer stand-in"
    assert call["params"] == {"name": "run_sql", "arguments": {"statement": "select customer_phone from ANALYTICS.gold.fct_orders"}}


def test_over_mcp_a_second_tool_is_refused(monkeypatch):
    server(monkeypatch, tools=(SQL_TOOL, {"name": "agent"}))
    with pytest.raises(RuntimeError, match=r"offers \['run_sql', 'agent'\], not one SQL tool"):
        check_access.mcp_reader("PLATFORM_ANALYST", "ANALYTICS.gold")


def test_over_mcp_an_error_and_an_answer_without_rows_are_not_read_as_values(monkeypatch):
    server(monkeypatch, result=text_result("does not exist or not authorized", error=True))
    with pytest.raises(RuntimeError, match="not authorized"):
        check_access.mcp_reader("PLATFORM_ANALYST", "ANALYTICS.gold")("select 1")
    server(monkeypatch, result=text_result('{"message": "done"}'))
    with pytest.raises(RuntimeError, match="holds no rows"):
        check_access.mcp_reader("PLATFORM_ANALYST", "ANALYTICS.gold")("select 1")


def test_over_mcp_every_missing_token_is_named_before_any_call(monkeypatch, capsys):
    for persona in ("ANALYST", "PII_READER", "KITCHEN_PARTNER"):
        monkeypatch.delenv(f"MCP_TOKEN_{persona}", raising=False)
    monkeypatch.setattr(check_access.requests, "post", None)
    assert check_access.main(["--via", "mcp"]) == 1
    assert capsys.readouterr().out.count("is empty, and --via mcp needs it") == 3
