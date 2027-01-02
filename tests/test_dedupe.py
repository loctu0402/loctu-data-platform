import re

import duckdb
import pytest
from jinja2 import Environment
from kb import ROOT

MACRO = (ROOT / "dbt" / "macros" / "dedupe.sql").read_text(encoding="utf-8")
FIRST, SECOND = "/files/wallet/transactions/day=2026-12-01/part-0.parquet", "/files/wallet/transactions/day=2026-12-02/part-0.parquet"


def kept(rows):
    db = duckdb.connect()
    db.execute("create table loaded (txn_id varchar, status varchar, _loaded_at timestamp, _source_file varchar)")
    db.executemany("insert into loaded values (?, ?, ?, ?)", rows)
    return db.execute(Environment().from_string(MACRO + "{{ dedupe('loaded', 'txn_id') }}").render()).df()["status"].tolist()


@pytest.mark.parametrize("reverse", [False, True])
def test_of_two_files_in_one_load_the_later_file_wins(reverse):
    rows = [("T1", "success", "2026-12-03 01:00:00", FIRST), ("T1", "failed", "2026-12-03 01:00:00", SECOND)]
    assert kept(sorted(rows, reverse=reverse)) == ["failed"]


def test_a_later_load_wins_over_a_later_file():
    assert kept([("T1", "success", "2026-12-04 01:00:00", FIRST), ("T1", "failed", "2026-12-03 01:00:00", SECOND)]) == ["success"]


def test_every_raw_table_the_macro_reads_in_its_default_order_has_a_source_file():
    script = (ROOT / "snowflake/setup/06_raw_tables.sql").read_text(encoding="utf-8")
    tables = {name.lower(): body for name, body in re.findall(r"create table if not exists RAW\.([\w.]+) \((.*?)\n\);", script, re.S)}
    read = set()
    for path in (ROOT / "dbt/models").rglob("*.sql"):
        model = path.read_text(encoding="utf-8")
        for relation in re.findall(r"dedupe\(([^\n]+?), '[^']+'\) \}\}", model):
            if not relation.startswith("source("):
                relation = re.search(r"from \{\{ (source\([^)]+\)) \}\}", model).group(1)
            read.add(".".join(re.fullmatch(r"source\('(\w+)', '(\w+)'\)", relation).groups()))
    assert len(read) == 11 and [name for name in read if "_SOURCE_FILE varchar" not in tables[name]] == []
