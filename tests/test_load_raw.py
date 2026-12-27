import re
from datetime import date, datetime, timezone

import pandas as pd
import pytest

import export_history
import fetch_sheets
import load_raw
import sf
from conftest import ROOT, SHORT, FakeBook, FakeLegacy
from fetch_market import FEEDS
from generate import tab_frames
from generator import build_world, local_day, slice_window
from landing import write_snapshot
from load_raw import RAW_TABLES, SOURCES, days_to_load, feed_frames, file_frames, history_frames, last_loaded, load
from sources import FILE_TABLES, HISTORY_TABLES, write_files, write_tab
from test_fetch import fixture_get

NOW = datetime(2026, 12, 2, 1, 0, tzinfo=timezone.utc)
AUDIT_COLUMNS = ["_loaded_at", "_batch_id", "_source_file"]
COLUMN_TYPES = {
    "opened_at": "timestamp_tz", "created_at": "timestamp_tz", "event_ts": "timestamp_tz", "loaded_at": "timestamp_tz",
    "ordered_at": "timestamp_tz", "picked_up_at": "timestamp_tz", "delivered_at": "timestamp_tz",
    "subtotal": "number(18,2)", "discount": "number(18,2)", "_origin": "varchar", "_cut_date": "date",
    "amount": "number(18,2)", "target_net_revenue": "number(18,2)", "brent_usd": "number(18,2)", "gold_usd_oz": "number(18,2)",
    "_loaded_at": "timestamp_tz", "_batch_id": "varchar", "_source_file": "varchar",
}


class FakeWarehouse:
    def __init__(self, last=None):
        self.last, self.queries, self.appended = last, [], []

    def cursor(self):
        return self

    def execute(self, sql):
        self.queries.append(sql)
        return self

    def fetchone(self):
        return (self.last,)

    def __enter__(self):
        return self

    def __exit__(self, *error):
        return False


@pytest.fixture
def warehouse(monkeypatch):
    fake, roles = FakeWarehouse(), []

    def write_pandas(conn, frame, table, database, schema, **options):
        conn.appended.append((f"{database}.{schema}.{table}", frame))
        return type("Result", (), {"nrows": len(frame)})

    monkeypatch.delenv("RAW_DATABASE", raising=False)
    monkeypatch.setattr(sf, "write_pandas", write_pandas)
    monkeypatch.setattr(sf, "connect", lambda role: roles.append(role) or fake)
    fake.roles = roles
    return fake


def files_through(root, last_day):
    world = build_world(SHORT)
    state = slice_window(world, None, last_day)
    write_files({table: state[table] for table in FILE_TABLES}, root, world)
    return state


def created_tables():
    ddl = (ROOT / "snowflake" / "setup" / "06_raw_tables.sql").read_text(encoding="utf-8")
    tables = {}
    for name, body in re.findall(r"create table if not exists (\S+) \((.*?)\n\);", ddl, re.S):
        columns = [line.strip().rstrip(",").lower().split() for line in body.strip().splitlines()]
        tables[name] = dict(columns)
        assert len(tables[name]) == len(columns), f"{name} names a column twice"
    return tables


def days_in(frame):
    return sorted(set(frame["_SOURCE_FILE"].str.extract(r"day=([\d-]+)")[0]))


def test_the_first_run_takes_every_day_and_the_next_day_takes_two():
    assert days_to_load(date(2026, 12, 2), None) is None
    assert days_to_load(date(2026, 12, 2), date(2026, 12, 1)) == [date(2026, 12, 1), date(2026, 12, 2)]


def test_a_run_after_a_gap_takes_every_day_since_the_last_load():
    assert days_to_load(date(2026, 12, 5), date(2026, 12, 1)) == [date(2026, 12, day) for day in range(1, 6)]


def test_a_backfill_of_an_older_day_takes_that_day_and_the_one_before():
    assert days_to_load(date(2026, 12, 2), date(2026, 12, 5)) == [date(2026, 12, 1), date(2026, 12, 2)]


def test_a_later_run_after_a_gap_holds_every_transaction_of_the_skipped_days(tmp_path):
    state = files_through(str(tmp_path), date(2026, 12, 5))
    loaded = file_frames(str(tmp_path), date(2026, 12, 5), date(2026, 12, 1))["wallet.transactions"]
    transactions = state["wallet.transactions"]
    skipped = transactions[local_day(transactions["created_at"]).between(date(2026, 12, 2), date(2026, 12, 3))]
    assert len(skipped) and set(skipped["txn_id"]) <= set(loaded["txn_id"])


def test_consecutive_file_batches_redeliver_the_previous_day(tmp_path):
    state = files_through(str(tmp_path), date(2026, 12, 2))
    first = file_frames(str(tmp_path), date(2026, 12, 1), None)["wallet.transactions"]
    second = file_frames(str(tmp_path), date(2026, 12, 2), date(2026, 12, 1))["wallet.transactions"]
    both = pd.concat([first, second])
    assert both["txn_id"].duplicated().any()
    assert set(both["txn_id"]) == set(state["wallet.transactions"]["txn_id"])
    assert second["_SOURCE_FILE"].str.contains("day=2026-12-0[12]").all()


def test_the_first_run_stops_at_the_as_of_day(tmp_path):
    files_through(str(tmp_path), date(2026, 12, 2))
    frames = file_frames(str(tmp_path), date(2026, 12, 1), None)
    assert [days_in(frame)[-1] for frame in frames.values()] == ["2026-12-01"] * len(FILE_TABLES)


def test_a_first_run_with_no_partition_names_the_table(tmp_path):
    with pytest.raises(FileNotFoundError, match="no wallet.accounts partition up to 2026-12-01"):
        file_frames(str(tmp_path), date(2026, 12, 1), None)


def test_a_rerun_for_the_same_day_reads_the_same_two_partitions(tmp_path):
    files_through(str(tmp_path), date(2026, 12, 2))
    first = file_frames(str(tmp_path), date(2026, 12, 2), date(2026, 12, 1))["wallet.transactions"]
    rerun = file_frames(str(tmp_path), date(2026, 12, 2), date(2026, 12, 2))["wallet.transactions"]
    assert days_in(rerun) == ["2026-12-01", "2026-12-02"]
    pd.testing.assert_frame_equal(rerun, first)


def test_a_missing_snapshot_is_left_out_not_invented(tmp_path):
    write_snapshot(str(tmp_path), "fx", date(2026, 12, 1), [{"obs_date": "2026-12-01", "usd_vnd": 25400.0}], "frankfurter", NOW)
    frames = feed_frames(str(tmp_path), ["fx", "gold"], date(2026, 12, 1), None)
    assert list(frames) == ["fx"] and frames["fx"]["_SOURCE_FILE"].iloc[0].endswith("fx/as_of=2026-12-01.json")


def test_a_refetched_feed_names_the_latest_snapshot(tmp_path):
    for refetch, rate in ((False, 25400.0), (True, 25500.0)):
        write_snapshot(str(tmp_path), "fx", date(2026, 12, 1), [{"obs_date": "2026-12-01", "usd_vnd": rate}], "frankfurter", NOW, refetch)
    frame = feed_frames(str(tmp_path), ["fx"], date(2026, 12, 1), None)["fx"]
    assert frame["usd_vnd"].tolist() == [25500.0]
    assert frame["_SOURCE_FILE"].tolist() == [f"{tmp_path}/fx/as_of=2026-12-01.r1.json"]


def test_a_load_appends_audit_columns_and_then_logs_each_table(warehouse, monkeypatch):
    monkeypatch.setenv("RAW_DATABASE", "RAW_TEST")
    frames = {"fx": pd.DataFrame({"obs_date": ["2026-12-01"]}), "oil": pd.DataFrame({"obs_date": ["2026-11-30", "2026-12-01"]})}
    assert load(warehouse, frames, date(2026, 12, 1), "batch-1", "market") == {"fx": 1, "oil": 2}
    (fx_table, fx), (oil_table, oil), (log_table, log) = warehouse.appended
    assert [fx_table, oil_table, log_table] == ["RAW_TEST.MARKET.FX_DAILY", "RAW_TEST.MARKET.OIL_DAILY", "RAW_TEST.AUDIT.LOAD_LOG"]
    assert set(fx["_BATCH_ID"]) == set(oil["_BATCH_ID"]) == {"batch-1"}
    assert str(fx["_LOADED_AT"].dtype.tz) == "UTC"
    assert log.drop(columns="LOADED_AT").to_dict("records") == [
        {"AS_OF": date(2026, 12, 1), "SOURCE": "market", "TABLE_NAME": "MARKET.FX_DAILY", "ROWS_LOADED": 1, "BATCH_ID": "batch-1"},
        {"AS_OF": date(2026, 12, 1), "SOURCE": "market", "TABLE_NAME": "MARKET.OIL_DAILY", "ROWS_LOADED": 2, "BATCH_ID": "batch-1"},
    ]
    assert (log["LOADED_AT"] == fx["_LOADED_AT"].iloc[0]).all()


def test_a_load_with_nothing_to_append_writes_no_log_row(warehouse):
    assert load(warehouse, {}, date(2026, 12, 1), "batch-1", "market") == {}
    assert warehouse.appended == []


@pytest.mark.parametrize("last", [None, date(2026, 12, 1)])
def test_the_last_loaded_day_comes_from_the_log_of_that_source(monkeypatch, last):
    monkeypatch.setenv("RAW_DATABASE", "RAW_TEST")
    conn = FakeWarehouse(last)
    assert last_loaded(conn, "files") == last
    assert conn.queries == ["select max(as_of) from RAW_TEST.AUDIT.LOAD_LOG where source = 'files'"]


def test_the_command_loads_two_days_of_files_as_the_loader(warehouse, tmp_path, monkeypatch, capsys):
    files_through(str(tmp_path), date(2026, 12, 2))
    warehouse.last = date(2026, 12, 1)
    monkeypatch.setenv("PLATFORM_FILES_ROOT", str(tmp_path))
    assert load_raw.main(["--as-of", "2026-12-02", "--source", "files"]) == 0
    assert warehouse.roles == ["PLATFORM_LOADER"]
    assert days_in(dict(warehouse.appended)["RAW.WALLET.TRANSACTIONS"]) == ["2026-12-01", "2026-12-02"]
    lines = capsys.readouterr().out.splitlines()
    assert [line.split(":")[0] for line in lines] == ["WALLET.ACCOUNTS", "WALLET.TRANSACTIONS", "WALLET.DAILY_RATES", "APP.EVENTS"]


def test_the_command_names_each_feed_without_a_snapshot(warehouse, tmp_path, monkeypatch, capsys):
    write_snapshot(str(tmp_path), "fx", date(2026, 12, 1), [{"obs_date": "2026-12-01", "usd_vnd": 25400.0}], "frankfurter", NOW)
    monkeypatch.setenv("PLATFORM_LANDING_ROOT", str(tmp_path))
    assert load_raw.main(["--as-of", "2026-12-01", "--source", "market"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        *[f"no snapshot for {feed} on 2026-12-01, skipped" for feed in ("holidays", "weather", "oil", "gold")],
        "MARKET.FX_DAILY: 1 rows appended",
    ]


def test_a_market_run_after_a_gap_loads_every_daily_snapshot_since_the_last_load(warehouse, tmp_path, monkeypatch):
    for day in range(1, 5):
        write_snapshot(str(tmp_path), "fx", date(2026, 12, day), [{"obs_date": f"2026-12-0{day}", "usd_vnd": 25400.0}], "frankfurter", NOW)
        write_snapshot(str(tmp_path), "holidays", date(2026, 12, day), [{"holiday_date": "2027-01-01", "holiday_name": "New Year"}], "holidays", NOW)
    monkeypatch.setenv("PLATFORM_LANDING_ROOT", str(tmp_path))
    assert load_raw.main(["--as-of", "2026-12-01", "--source", "market"]) == 0
    warehouse.last = date(2026, 12, 1)
    assert load_raw.main(["--as-of", "2026-12-04", "--source", "market"]) == 0
    raw = {table: [frame for name, frame in warehouse.appended if name == table] for table, _ in warehouse.appended}
    assert set(pd.concat(raw["RAW.MARKET.FX_DAILY"])["obs_date"]) == {f"2026-12-0{day}" for day in range(1, 5)}
    assert [len(frame) for frame in raw["RAW.MARKET.HOLIDAYS"]] == [1, 1]


def test_the_first_market_run_takes_every_daily_snapshot_up_to_the_as_of_day(tmp_path):
    for day in range(1, 5):
        write_snapshot(str(tmp_path), "fx", date(2026, 12, day), [{"obs_date": f"2026-12-0{day}", "usd_vnd": 25400.0}], "frankfurter", NOW)
    frame = feed_frames(str(tmp_path), ["fx"], date(2026, 12, 3), None)["fx"]
    assert frame["obs_date"].tolist() == ["2026-12-01", "2026-12-02", "2026-12-03"]


def test_the_command_needs_an_as_of_day(warehouse, capsys):
    with pytest.raises(SystemExit) as stopped:
        load_raw.main(["--source", "files"])
    assert stopped.value.code == 2 and "--as-of" in capsys.readouterr().err
    assert warehouse.roles == []


def test_every_loaded_table_has_a_raw_name_and_a_create_statement():
    ddl = (ROOT / "snowflake" / "setup" / "06_raw_tables.sql").read_text(encoding="utf-8").upper()
    for schema, table in RAW_TABLES.values():
        assert f"{schema}.{table}" in ddl
    assert sorted([*(name for names in SOURCES.values() for name in names), *HISTORY_TABLES]) == sorted(RAW_TABLES)


def test_the_create_statements_hold_the_columns_the_loader_appends(warehouse, tmp_path):
    root, day = str(tmp_path), date(2026, 12, 2)
    state = files_through(root, day)
    book = FakeBook()
    for tab, frame in tab_frames(state, day).items():
        write_tab(frame, book.worksheet(tab))
    feeds = {f"ops_{tab}": rows for tab, rows in fetch_sheets.rows(book).items()}
    feeds["holidays"] = FEEDS["holidays"](day)
    feeds["weather"] = FEEDS["weather"](day, get=fixture_get("weather"))
    feeds["fx"] = FEEDS["fx"](day, get=fixture_get("fx"))
    feeds["oil"] = [{"obs_date": "2026-12-02", "brent_usd": 80.1}]
    feeds["gold"] = [{"obs_date": "2026-12-02", "gold_usd_oz": 2400.5}]
    for feed, rows in feeds.items():
        write_snapshot(root, feed, day, rows, "stand-in", NOW)

    load(warehouse, file_frames(root, day, None), day, "batch-1", "files")
    load(warehouse, feed_frames(root, SOURCES["ops"] + SOURCES["market"], day, None), day, "batch-1", "ops")
    for table in HISTORY_TABLES:
        export_history.export(FakeLegacy(), table, day, root)
    load(warehouse, history_frames(root, day), day, "batch-1", "history")

    created = created_tables()
    appended = {name: sorted(column.lower() for column in frame.columns) for name, frame in warehouse.appended}
    assert {name: sorted(columns) for name, columns in created.items()} == appended
    assert all(list(columns)[-3:] == AUDIT_COLUMNS for name, columns in created.items() if name != "RAW.AUDIT.LOAD_LOG")


def test_timestamps_money_and_audit_columns_keep_their_types():
    typed = {(name, column): kind for name, columns in created_tables().items()
             for column, kind in columns.items() if column in COLUMN_TYPES}
    assert typed == {(name, column): COLUMN_TYPES[column] for name, column in typed}
    assert {column for name, column in typed} == set(COLUMN_TYPES)
