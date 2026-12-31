import re

import pytest
import yaml
from build_semantic import VIEWS
from kb import ROOT, git_files

SETUP = sorted((ROOT / "snowflake" / "setup").glob("*.sql"))
PERSONAS = ("PLATFORM_ANALYST", "PLATFORM_PII_READER", "PLATFORM_KITCHEN_PARTNER")


def test_setup_scripts_are_numbered_in_run_order():
    numbers = [path.name[:2] for path in SETUP]
    assert numbers == sorted(numbers) and numbers[:5] == ["01", "02", "03", "04", "05"]


def test_every_create_can_run_twice():
    for path in SETUP:
        for text in path.read_text(encoding="utf-8").split(";"):
            statement = " ".join(text.lower().split())
            if re.match(r"create (or replace |or alter )?(transient |temporary )?(database|schema|table)\b", statement):
                assert " if not exists " in statement, f"{path.name}: {statement[:60]}"
            elif statement.startswith("create "):
                assert (" if not exists " in statement or statement.startswith("create or replace ")
                        or statement.startswith("create or alter ")), f"{path.name}: {statement[:60]}"


def test_no_tracked_file_holds_a_secret():
    for name in git_files("ls-files"):
        text = (ROOT / name).read_text(encoding="utf-8", errors="ignore")
        assert "BEGIN " + "PRIVATE KEY" not in text and "BEGIN " + "ENCRYPTED PRIVATE KEY" not in text, name
        assert not re.search(r"password\s*[=:]\s*['\"][^'\"{]", text, re.I), name


def test_no_script_uses_the_dropped_project_name():
    assert not any("sao" + "la" in path.read_text(encoding="utf-8").lower() for path in SETUP)


def test_the_scripts_name_exactly_these_objects():
    text = " ".join(path.read_text(encoding="utf-8") for path in SETUP)
    assert set(re.findall(r"\b[A-Z][A-Z0-9_]+\b", re.sub(r"'[^']*'", "", text))) == {
        "PLATFORM_LOADER", "PLATFORM_FIVETRAN", "PLATFORM_TRANSFORMER", "PLATFORM_CI", "PLATFORM_DEVELOPER",
        "PLATFORM_ANALYST", "PLATFORM_PII_READER", "PLATFORM_KITCHEN_PARTNER",
        "PLATFORM_SVC", "PLATFORM_CI_SVC", "FIVETRAN_SVC", "SIGMA_SVC", "DEMO_ANALYST", "DEMO_PII", "DEMO_PARTNER_K03",
        "RAW", "ANALYTICS", "ANALYTICS_DEV", "ANALYTICS_CI", "ANALYTICS_STAGING",
        "PLATFORM_WH", "PLATFORM_MCP_WH", "PLATFORM_MONITOR", "PLATFORM_MCP_MONITOR",
        "WALLET", "APP", "OPS", "MARKET", "AUDIT",
        "ACCOUNTS", "TRANSACTIONS", "DAILY_RATES", "EVENTS", "MONTHLY_TARGETS", "TRAILING_4W_RATING",
        "HOLIDAYS", "WEATHER_DAILY", "FX_DAILY", "OIL_DAILY", "GOLD_DAILY", "LOAD_LOG",
        "KITCHEN_HISTORY", "KITCHENS", "ORDERS", "DELIVERIES",
        "GOVERNANCE", "KITCHEN_ACCESS", "MASK_PHONE", "KITCHEN_ROWS", "GOLD", "ANALYTICS_GOLD",
        "SEMANTIC", "PLATFORM_MCP", "KITCHEN_REVENUE", "LOAD_HEALTH", "SYSTEM_EXECUTE_SQL", "SQL",
        "SNOWFLAKE", "CORTEX_USER", "CORTEX_AGENT_USER", "PUBLIC",
        "LOCAL", "REVOKE_FROM_PUBLIC_APPLICATION_ROLE", "CORTEX_MODELS_ALLOWLIST",
    }
    objects = re.sub(r"(?m)^\s*platform \w+,$", "", text)
    names = re.findall(r"\b(?:platform|fivetran|sigma|raw|analytics)(?:_\w+)?\b", objects, re.I)
    assert [name for name in names if not name.isupper()] == []


def test_the_scripts_keep_the_cost_settings():
    text = " ".join(path.read_text(encoding="utf-8") for path in SETUP)
    expected = {"auto_suspend = 60": 2, "auto_resume = true": 2, "initially_suspended = true": 2,
                "statement_timeout_in_seconds = 600": 1, "statement_timeout_in_seconds = 30": 4, "credit_quota = 20": 2, "credit_quota = 5": 2,
                "on 75 percent do notify": 4, "on 100 percent do suspend": 4}
    assert {setting: len(re.findall(re.escape(setting) + r"\b", text)) for setting in expected} == expected


def test_each_monitor_warns_at_75_percent_before_it_suspends():
    found = [statement for statement in statements() if "credit_quota" in statement]
    assert len(found) == 4
    for statement in found:
        assert statement.endswith("triggers on 75 percent do notify on 100 percent do suspend"), statement


def statements():
    text = "\n".join(path.read_text(encoding="utf-8") for path in SETUP)
    return [" ".join(statement.split()) for statement in text.split(";") if statement.strip()]


def grants_to(kind, name):
    found = []
    for statement in statements():
        if re.match(r"(grant|revoke)\b", statement, re.I):
            match = re.fullmatch(r"(grant|revoke) (.+) (?:to|from) (role|user) (\w+)(?: copy current grants)?", statement)
            assert match, f"this test cannot read: {statement}"
            if match[1] == "grant" and match[3] == kind and match[4].upper() == name:
                found.append(match[2])
    return sorted(found)


def test_each_database_has_one_owner():
    owners = [re.fullmatch(r"grant ownership on database (\w+) to role (\w+) copy current grants", statement) for statement in statements()]
    assert [match.groups() for match in owners if match] == [
        ("ANALYTICS", "PLATFORM_TRANSFORMER"), ("ANALYTICS_DEV", "PLATFORM_TRANSFORMER"),
        ("ANALYTICS_CI", "PLATFORM_CI"), ("ANALYTICS_STAGING", "PLATFORM_CI")]


def test_raw_is_written_by_two_roles_and_read_by_three():
    found = {}
    for statement in statements():
        match = re.fullmatch(r"grant (.+) on (?:.+ in )?database RAW to role (\w+)", statement)
        if match:
            found.setdefault(match[2], set()).update(match[1].split(", "))
    reads, writes = {"usage", "select"}, {"usage", "create schema"}
    assert found == {"PLATFORM_LOADER": writes, "PLATFORM_FIVETRAN": writes,
                     "PLATFORM_TRANSFORMER": reads, "PLATFORM_CI": reads, "PLATFORM_DEVELOPER": reads}


def test_every_service_user_is_a_service_and_every_demo_user_a_person():
    users = dict(re.findall(r"create user if not exists (\w+) type = (\w+)", " ".join(statements())))
    assert users == {"PLATFORM_SVC": "service", "PLATFORM_CI_SVC": "service", "FIVETRAN_SVC": "service", "SIGMA_SVC": "service",
                     "DEMO_ANALYST": "person", "DEMO_PII": "person", "DEMO_PARTNER_K03": "person"}
    assert sum(statement.startswith("create user") for statement in statements()) == len(users)


@pytest.mark.parametrize("user, role", [
    ("DEMO_ANALYST", "PLATFORM_ANALYST"), ("DEMO_PII", "PLATFORM_PII_READER"), ("DEMO_PARTNER_K03", "PLATFORM_KITCHEN_PARTNER")])
def test_a_demo_person_holds_one_role_and_the_cost_limits(user, role):
    [created] = [statement for statement in statements() if statement.startswith(f"create user if not exists {user} ")]
    assert created.removeprefix(f"create user if not exists {user} ") == (
        f"type = person default_role = {role} default_warehouse = PLATFORM_MCP_WH default_secondary_roles = () "
        f"statement_timeout_in_seconds = 30 rows_per_resultset = 1000 query_tag = '{user.lower()}'")
    assert grants_to("user", user) == [f"role {role}"]


@pytest.mark.parametrize("role", PERSONAS)
def test_a_persona_role_holds_exactly_these_grants(role):
    assert grants_to("role", role) == [
        "database role SNOWFLAKE.CORTEX_AGENT_USER",
        "select on future semantic views in schema ANALYTICS.SEMANTIC",
        "usage on database ANALYTICS",
        "usage on database ANALYTICS_STAGING",
        "usage on mcp server ANALYTICS.SEMANTIC.PLATFORM_MCP",
        "usage on schema ANALYTICS.GOLD",
        "usage on schema ANALYTICS.SEMANTIC",
        "usage on schema ANALYTICS_STAGING.ANALYTICS_GOLD",
        "usage on warehouse PLATFORM_MCP_WH",
    ]


def test_everyone_receives_nothing():
    assert grants_to("role", "PUBLIC") == []


RAW_READER = ["select on future tables in database RAW", "usage on database RAW", "usage on future schemas in database RAW"]


@pytest.mark.parametrize("role, grants", [
    ("PLATFORM_CI", RAW_READER + [
        "apply on masking policy ANALYTICS.GOVERNANCE.MASK_PHONE",
        "apply on row access policy ANALYTICS.GOVERNANCE.KITCHEN_ROWS",
        "ownership on database ANALYTICS_CI",
        "ownership on database ANALYTICS_STAGING",
        "select on future tables in database ANALYTICS",
        "select on future views in database ANALYTICS",
        "usage on database ANALYTICS",
        "usage on future schemas in database ANALYTICS",
        "usage on warehouse PLATFORM_WH",
    ]),
    ("PLATFORM_DEVELOPER", RAW_READER + ["usage on warehouse PLATFORM_WH", "usage, create schema on database ANALYTICS_DEV"]),
])
def test_ci_reads_production_and_a_developer_has_no_grant_on_it(role, grants):
    assert grants_to("role", role) == sorted(grants)


def test_the_service_users_hold_these_roles():
    assert grants_to("user", "PLATFORM_SVC") == [
        "role PLATFORM_ANALYST", "role PLATFORM_KITCHEN_PARTNER", "role PLATFORM_LOADER", "role PLATFORM_PII_READER", "role PLATFORM_TRANSFORMER"]
    assert grants_to("user", "PLATFORM_CI_SVC") == ["role PLATFORM_CI"]
    assert grants_to("user", "FIVETRAN_SVC") == ["role PLATFORM_FIVETRAN"]
    assert grants_to("user", "SIGMA_SVC") == ["role PLATFORM_ANALYST"]


def test_only_the_owners_of_the_builds_may_attach_a_policy():
    applied = [statement for statement in statements() if statement.startswith("grant apply")]
    assert applied == ["grant apply on masking policy ANALYTICS.GOVERNANCE.MASK_PHONE to role PLATFORM_CI",
                       "grant apply on row access policy ANALYTICS.GOVERNANCE.KITCHEN_ROWS to role PLATFORM_CI"]


def test_no_role_may_read_the_query_history_of_others():
    grants = [statement.lower() for statement in statements() if statement.startswith("grant")]
    opened = re.compile(r"\b(all|monitor|monitor usage|monitor execution|operate|audit|imported privileges|governance_viewer)\b")
    assert [grant for grant in grants if opened.search(grant)] == []


def test_no_role_and_no_user_gets_accountadmin():
    assert not any("accountadmin" in statement.lower() and statement != "use role accountadmin" for statement in statements())


def sql_tool():
    servers = [statement for statement in "\n".join(path.read_text(encoding="utf-8") for path in SETUP).split(";") if "create or replace mcp server" in statement]
    assert len(servers) == 1
    specification = yaml.safe_load(servers[0].split("$$")[1])
    assert set(specification) == {"tools"}
    [tool] = specification["tools"]
    return tool


def test_the_mcp_server_offers_one_read_only_sql_tool_and_no_other():
    tool = sql_tool()
    assert tool["type"] == "SYSTEM_EXECUTE_SQL"
    assert tool["config"] == {"read_only": True, "query_timeout": 30, "warehouse": "PLATFORM_MCP_WH"}


def test_the_sql_tool_carries_the_answer_rules_of_the_knowledge_base():
    rules = (ROOT / "kb" / "rules.md").read_text(encoding="utf-8")
    for number in (3, 5):
        [rule] = re.findall(rf"^{number}\. (.+)$", rules, flags=re.MULTILINE)
        assert rule in sql_tool()["description"]
    warning = "Name every short or missing day with its source and say that the number may be understated."
    assert warning in rules and warning in sql_tool()["description"]


def test_the_sql_tool_routes_to_each_semantic_view_and_stays_short():
    description = sql_tool()["description"]
    assert set(re.findall(r"ANALYTICS\.SEMANTIC\.(\w+)", description)) == {view for view, _ in VIEWS.values()}
    assert len(description) < 2500


def test_the_service_role_owns_the_schema_of_the_semantic_view():
    script = [statement for statement in statements() if statement.startswith("use role") or "ANALYTICS.SEMANTIC" in statement]
    place = script.index("create schema if not exists ANALYTICS.SEMANTIC")
    assert script[place - 1] == "use role PLATFORM_TRANSFORMER"


def test_every_model_is_closed_before_the_agent_role_is_granted():
    order = statements()
    revoked = order.index("revoke database role SNOWFLAKE.CORTEX_USER from role PUBLIC")
    granted = order.index("grant database role SNOWFLAKE.CORTEX_AGENT_USER to role PLATFORM_ANALYST")
    assert order[revoked - 1] == "use role accountadmin"
    for limit in ("call SNOWFLAKE.LOCAL.REVOKE_FROM_PUBLIC_APPLICATION_ROLE('APP_ROLE', 'CORTEX-MODEL-ROLE-ALL')",
                  "alter account set CORTEX_MODELS_ALLOWLIST = 'None'"):
        assert revoked < order.index(limit) < granted
    assert not any(statement.lower().startswith("grant application role") for statement in order)


def test_the_ai_functions_are_taken_from_everyone():
    assert "revoke database role SNOWFLAKE.CORTEX_USER from role PUBLIC" in statements()
    assert [statement for statement in statements() if "CORTEX_USER" in statement and statement.startswith("grant")] == []
