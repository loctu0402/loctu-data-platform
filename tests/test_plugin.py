import json
import re

import pytest
from kb import ROOT

PLUGIN = ROOT / "plugin" / "kitchen-analytics"
MARKETPLACE = ROOT / ".claude-plugin" / "marketplace.json"
SECRET = re.compile(
    r"\b(?:password|passphrase|secret|token|api[_-]?key|private[_-]?key|authorization)\b[\"']?\s*[:=]"
    r"|\bbearer\s+\S|-----BEGIN|\beyJ[\w-]{8}|\b(?=\w*\d)[A-Za-z0-9]{32,}\b",
    re.I,
)
ACCOUNT = re.compile(
    r"(?<!\$\{SNOWFLAKE_ACCOUNT\})\.snowflakecomputing\.com"
    r"|\bSNOWFLAKE_ACCOUNT\b[\"']?\s*(?::-|[:=])|\b[a-z]{2}\d{5}\b",
    re.I,
)


def test_no_file_of_the_plugin_holds_a_secret_or_an_account_name():
    files = [path for path in (ROOT / "plugin").rglob("*") if path.is_file()] + [MARKETPLACE]
    assert PLUGIN / ".mcp.json" in files
    texts = {path.relative_to(ROOT).as_posix(): path.read_text(encoding="utf-8") for path in files}
    assert [name for name, text in texts.items() if SECRET.search(text) or ACCOUNT.search(text)] == []


@pytest.mark.parametrize("text", [
    '"password": "swordfish"',
    "PRIVATE_KEY=abc",
    '"Authorization": "x"',
    "Bearer ${MY_VALUE}",
    "-----BEGIN PRIVATE KEY-----",
    "eyJraWQiOiJ",
    "0123456789abcdef0123456789abcdef",
])
def test_the_scan_finds_a_secret(text):
    assert SECRET.search(text)


@pytest.mark.parametrize("text", [
    "https://acme-demo.snowflakecomputing.com/api",
    "SNOWFLAKE_ACCOUNT=acme-demo",
    "${SNOWFLAKE_ACCOUNT:-acme-demo}",
    "account ab12345",
])
def test_the_scan_finds_an_account_name(text):
    assert ACCOUNT.search(text)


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
