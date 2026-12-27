import re

from kb import ROOT, git_files

SETUP = sorted((ROOT / "snowflake" / "setup").glob("*.sql"))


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
        "PLATFORM_SVC", "PLATFORM_CI_SVC", "FIVETRAN_SVC", "SIGMA_SVC",
        "RAW", "ANALYTICS", "ANALYTICS_DEV", "ANALYTICS_CI", "ANALYTICS_STAGING",
        "PLATFORM_WH", "PLATFORM_MCP_WH", "PLATFORM_MONITOR", "PLATFORM_MCP_MONITOR",
        "WALLET", "APP", "OPS", "MARKET", "AUDIT",
        "ACCOUNTS", "TRANSACTIONS", "DAILY_RATES", "EVENTS", "MONTHLY_TARGETS", "TRAILING_4W_RATING",
        "HOLIDAYS", "WEATHER_DAILY", "FX_DAILY", "OIL_DAILY", "GOLD_DAILY", "LOAD_LOG",
        "KITCHEN_HISTORY", "KITCHENS", "ORDERS", "DELIVERIES",
        "GOVERNANCE", "KITCHEN_ACCESS", "MASK_PHONE", "KITCHEN_ROWS",
    }
    objects = re.sub(r"(?m)^\s*platform \w+,$", "", text)
    names = re.findall(r"\b(?:platform|fivetran|sigma|raw|analytics)(?:_\w+)?\b", objects, re.I)
    assert [name for name in names if not name.isupper()] == []


def test_the_scripts_keep_the_cost_settings():
    text = " ".join(path.read_text(encoding="utf-8") for path in SETUP)
    expected = {"auto_suspend = 60": 2, "auto_resume = true": 2, "initially_suspended = true": 2,
                "statement_timeout_in_seconds = 600": 1, "credit_quota = 20": 2, "credit_quota = 5": 2,
                "on 100 percent do suspend": 2}
    assert {setting: len(re.findall(re.escape(setting) + r"\b", text)) for setting in expected} == expected
