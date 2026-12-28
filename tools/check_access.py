import argparse
import json
import os
import sys

import requests
import sf

ROLES = ("PLATFORM_ANALYST", "PLATFORM_PII_READER", "PLATFORM_KITCHEN_PARTNER")
PHONES = "select distinct customer_phone from {gold}.fct_orders where customer_phone is not null limit 1000"
SAVINGS = "select date_day from {gold}.fct_savings_daily limit 1"
MODELS = """show cortex base models in schema SNOWFLAKE.MODELS ->> select "name" from $1"""
ALLOWLIST = """show parameters like 'CORTEX_MODELS_ALLOWLIST' in account ->> select "value" from $1"""


def checks(as_role):
    problems = []
    for role in ROLES:
        phones = as_role[role](PHONES)
        if not phones:
            problems.append(f"{role} finds no phone in fct_orders, so the mask is not proven")
        elif role == "PLATFORM_PII_READER":
            if any(phone.startswith("*") for phone in phones):
                problems.append(f"{role} reads a masked phone")
        elif not all(phone.startswith("*") for phone in phones):
            problems.append(f"{role} reads an unmasked phone")
    partner = as_role["PLATFORM_KITCHEN_PARTNER"]
    for table in ("fct_orders", "agg_kitchen_daily"):
        kitchens = sorted(set(partner(f"select distinct kitchen_id from {{gold}}.{table}")))
        if kitchens != ["K03"]:
            problems.append(f"PLATFORM_KITCHEN_PARTNER reads kitchens {kitchens} in {table}, not K03 alone")
    try:
        as_role["PLATFORM_ANALYST"](SAVINGS)
    except Exception as error:
        problems.append(f"PLATFORM_ANALYST cannot read savings, so the refusal of the partner proves nothing: {error}")
    try:
        partner(SAVINGS)
        problems.append("PLATFORM_KITCHEN_PARTNER can read savings")
    except Exception as error:
        if "not authorized" not in str(error):
            raise
    return problems


def model_problems(as_role):
    problems = []
    for role, read in as_role.items():
        models = read(MODELS)
        if models:
            problems.append(f"{role} may use {len(models)} Cortex models, so it can run an agent on the account's bill")
        allowlist = read(ALLOWLIST)
        if not allowlist:
            problems.append(f"{role} cannot read CORTEX_MODELS_ALLOWLIST, so the limit on Cortex models is not proven")
        elif allowlist != ["None"]:
            problems.append(f"{role} reads CORTEX_MODELS_ALLOWLIST as {allowlist[0]}, not None")
    return problems


def sql_reader(role, gold):
    conn = sf.connect(role)
    sf.scalar(conn, "use warehouse PLATFORM_MCP_WH")
    return lambda sql: [row[0] for row in conn.cursor().execute(sql.replace("{gold}", gold)).fetchall()]


def token_name(role):
    return role.replace("PLATFORM_", "MCP_TOKEN_")


def rows(value):
    if isinstance(value, list) and value and all(isinstance(row, list) for row in value):
        return value
    if isinstance(value, dict):
        value = list(value.values())
    if not isinstance(value, list):
        return None
    for child in value:
        found = rows(child)
        if found:
            return found
    return None


def mcp_reader(role, gold):
    account = os.environ["SNOWFLAKE_ACCOUNT"].replace("_", "-")
    url = f"https://{account}.snowflakecomputing.com/api/v2/databases/ANALYTICS/schemas/SEMANTIC/mcp-servers/PLATFORM_MCP"
    headers = {"Authorization": f"Bearer {os.environ[token_name(role)]}", "Accept": "application/json, text/event-stream"}

    def call(method, params):
        response = requests.post(url, headers=headers, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, timeout=60)
        response.raise_for_status()
        events = [line.removeprefix("data:") for line in response.text.splitlines() if line.startswith("data:")]
        message = json.loads(events[-1] if events else response.text)
        if "error" in message:
            raise RuntimeError(message["error"]["message"])
        return message["result"]

    tools = call("tools/list", {})["tools"]
    if len(tools) != 1:
        raise RuntimeError(f"PLATFORM_MCP offers {[tool['name'] for tool in tools]}, not one SQL tool")
    [argument] = tools[0]["inputSchema"]["properties"]

    def read(sql):
        result = call("tools/call", {"name": tools[0]["name"], "arguments": {argument: sql.replace("{gold}", gold)}})
        text = result["content"][0]["text"]
        if result.get("isError"):
            raise RuntimeError(text)
        found = rows(json.loads(text))
        if not found:
            raise RuntimeError(f"the answer of PLATFORM_MCP to {role} holds no rows")
        return [row[0] for row in found]

    return read


def main(argv=None):
    ap = argparse.ArgumentParser(description="Access check: what each persona role sees of the phone, the kitchens and the savings.")
    ap.add_argument("--via", choices=["sql", "mcp"], default="sql", help="sql takes each role in turn; mcp signs in with the token of each demo person")
    ap.add_argument("--target", choices=["staging", "prod"], default="prod")
    args = ap.parse_args(argv)
    if args.via == "mcp":
        missing = [token_name(role) for role in ROLES if not os.environ.get(token_name(role))]
        for name in missing:
            print(f"  - {name} is empty, and --via mcp needs it")
        if missing:
            return 1
    gold = "ANALYTICS_STAGING.analytics_gold" if args.target == "staging" else f"{os.environ.get('DW_DATABASE', 'ANALYTICS')}.gold"
    reader = mcp_reader if args.via == "mcp" else sql_reader
    as_role = {role: reader(role, gold) for role in ROLES}
    problems = checks(as_role)
    if args.via == "sql":
        problems += model_problems(as_role)
    for problem in problems:
        print(f"  - {problem}")
    if problems:
        return 1
    print(f"access rules hold for {len(ROLES)} roles")
    return 0


if __name__ == "__main__":
    sys.exit(main())
