import re

from conftest import ROOT

PAGES = sorted((ROOT / "docs" / "operations").glob("*.md"))
QUOTE = re.compile(r"```\w+\n# ([\w./]+)\n(.*?)```", re.S)


def test_every_line_of_code_a_page_quotes_is_in_the_file_it_names():
    quotes = [(page.name, path, body) for page in PAGES for path, body in QUOTE.findall(page.read_text(encoding="utf-8"))]
    assert {path for page, path, body in quotes} >= {"ingestion/sources.py", "ingestion/fetch_sheets.py", "tools/bq.py"}
    for page, path, body in quotes:
        source = (ROOT / path).read_text(encoding="utf-8")
        assert [line for line in body.splitlines() if line.strip() not in source] == [], f"{page} quotes {path}"


def test_every_page_is_in_the_index():
    index = (ROOT / "docs" / "operations" / "README.md").read_text(encoding="utf-8").partition("\n## Pages\n")[2].partition("\n## ")[0]
    assert [page.name for page in PAGES if page.name != "README.md" and f"| [{page.name}]({page.name}) |" not in index] == []
