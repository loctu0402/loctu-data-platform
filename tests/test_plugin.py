import json
import re

import pytest
from kb import ROOT

PLUGIN = ROOT / "plugin" / "kitchen-analytics"
MARKETPLACE = ROOT / ".claude-plugin" / "marketplace.json"
SECRET = re.compile(
    r"(?:password|passphrase|secret|token|api[_-]?key|private[_-]?key|authorization)\w*[\"']?\s*[:=]"
    r"|\bbearer\s+\S|-----BEGIN|\beyJ[\w-]{8}|\bgh[a-z]_\w{20}|\bAKIA\w{12}|://[^\s/:@]+:[^\s/@]+@"
    r"|\b(?=\w*\d)[A-Za-z0-9]{32,}\b",
    re.I,
)
ACCOUNT = re.compile(
    r"(?<!\$\{SNOWFLAKE_ACCOUNT\})\.snowflakecomputing\.com"
    r"|account(?:_name|_identifier)?[\"']?\s*[:=]|\baccount\s+(?:is\s+)?\w+-\w|\b[a-z]{2}\d{5}\b",
    re.I,
)


def leaks(files):
    texts = {path: path.read_text(encoding="utf-8") for path in files}
    return [path for path, text in texts.items() if SECRET.search(text) or ACCOUNT.search(text)]


def test_no_file_of_the_plugin_holds_a_secret_or_an_account_name():
    files = [path for path in (ROOT / "plugin").rglob("*") if path.is_file()] + [MARKETPLACE]
    assert PLUGIN / ".mcp.json" in files
    assert leaks(files) == []


@pytest.mark.parametrize("text", [
    '"password": "example"',
    "SNOWFLAKE_PASSWORD=example",
    "PRIVATE_KEY=example",
    "SNOWFLAKE_PRIVATE_KEY=example",
    "MY_TOKEN=example",
    '"client_secret": "example"',
    '"clientSecret": "example"',
    "access_token: example",
    '"Authorization": "example"',
    "Bearer ${MY_VALUE}",
    "-----BEGIN CERTIFICATE-----",
    "eyJ" + "x" * 12,
    "ghp_" + "x" * 36,
    "AKIA" + "X" * 16,
    "0123456789abcdef0123456789abcdef",
    "https://example-user:example-word@example.com",
])
def test_a_file_with_a_secret_is_found(tmp_path, text):
    path = tmp_path / "SKILL.md"
    path.write_text(f"Some text.\n{text}\n", encoding="utf-8")
    assert leaks([path]) == [path]


@pytest.mark.parametrize("text", [
    "https://acme-demo.snowflakecomputing.com/api",
    "SNOWFLAKE_ACCOUNT=acme-demo",
    "${SNOWFLAKE_ACCOUNT:-acme-demo}",
    '"account": "acme-demo"',
    "snow sql --account acme-demo",
    "The account is acme-demo.",
    "Sign in to the account acme-demo first.",
    "account ab12345",
])
def test_a_file_with_an_account_name_is_found(tmp_path, text):
    path = tmp_path / "SKILL.md"
    path.write_text(f"Some text.\n{text}\n", encoding="utf-8")
    assert leaks([path]) == [path]


def test_the_mcp_entry_is_the_address_of_the_server_and_nothing_else():
    address = "https://${SNOWFLAKE_ACCOUNT}.snowflakecomputing.com/api/v2/databases/ANALYTICS/schemas/SEMANTIC/mcp-servers/PLATFORM_MCP"
    entry = json.loads((PLUGIN / ".mcp.json").read_text(encoding="utf-8"))
    assert entry == {"mcpServers": {"platform": {"type": "http", "url": address}}}


def test_the_plugin_brings_skills_and_a_connection_and_no_code():
    manifest = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    assert set(manifest) == {"name", "displayName", "description", "author", "repository"}
    assert {path.name for path in PLUGIN.iterdir()} <= {".claude-plugin", ".mcp.json", "skills", "templates", "references"}
    assert {path.suffix for path in PLUGIN.rglob("*") if path.is_file()} <= {".json", ".md"}


def test_the_marketplace_lists_the_plugin_under_its_own_name():
    manifest = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    entry, = json.loads(MARKETPLACE.read_text(encoding="utf-8"))["plugins"]
    assert entry["name"] == manifest["name"]
    assert (ROOT / entry["source"]).resolve() == PLUGIN.resolve()


@pytest.mark.parametrize("name", ["ask-for-a-number", "find-the-driver", "weekly-report"])
def test_a_skill_is_short_takes_definitions_from_the_glossary_and_ends_with_the_reply(name):
    text = (PLUGIN / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
    assert len(text.splitlines()) < 40
    assert text.startswith(f"---\nname: {name}\ndescription: ")
    assert "${CLAUDE_PLUGIN_ROOT}/references/glossary.md" in text and "only source of definitions" in text
    assert "semantic views stand in place of the `gold` tables" in text
    assert re.findall(r"^## (.+)$", text, re.M)[-1] == "Reply"


def test_every_file_a_skill_names_is_in_the_plugin():
    named = {path for skill in PLUGIN.rglob("SKILL.md") for path in re.findall(r"\$\{CLAUDE_PLUGIN_ROOT\}/([\w./-]+\.md)", skill.read_text(encoding="utf-8"))}
    assert named == {"references/glossary.md", "skills/ask-for-a-number/SKILL.md", "templates/weekly-report.md"}
    assert [path for path in named if not (PLUGIN / path).is_file()] == []
