from datetime import date

import pandas as pd
import pytest

import bq
import export_history
import load_raw
from conftest import FakeLegacy
from export_history import bronze_name, export
from sources import DTYPES, HISTORY_TABLES
from test_load_raw import created_tables, warehouse

CUT = date(2026, 12, 1)


def test_bronze_names_keep_the_dataset_per_source():
    assert bronze_name("wallet.accounts") == "bronze_wallet.accounts"
    assert bronze_name("app.events") == "bronze_app.events"


@pytest.mark.parametrize("table, key, kept", [
    ("kitchen.kitchens", "kitchen_id", ["K01"]),
    ("kitchen.orders", "order_id", ["O1"]),
    ("kitchen.deliveries", "order_id", ["O1"]),
])
def test_export_keeps_days_up_to_the_cut(tmp_path, table, key, kept):
    path = export(FakeLegacy(), table, CUT, str(tmp_path))
    assert path == f"{tmp_path}/history/2026-12-01/{table}.parquet"
    frame = pd.read_parquet(path)
    assert frame[key].tolist() == kept
    assert list(frame.columns) == [column for column in DTYPES[table] if column != "customer_phone"]


def test_export_refuses_to_overwrite(tmp_path):
    path = export(FakeLegacy(), "kitchen.orders", CUT, str(tmp_path))
    with open(path, "rb") as file:
        first = file.read()
    legacy = FakeLegacy()
    with pytest.raises(FileExistsError, match="kitchen.orders.parquet"):
        export(legacy, "kitchen.orders", CUT, str(tmp_path))
    assert legacy.queries == []
    with open(path, "rb") as file:
        assert file.read() == first


def test_export_refuses_a_table_that_is_not_in_the_history(tmp_path):
    legacy = FakeLegacy()
    with pytest.raises(ValueError, match="wallet.accounts is not a history table"):
        export(legacy, "wallet.accounts", CUT, str(tmp_path))
    assert legacy.queries == []


def test_export_with_no_rows_up_to_the_cut_writes_nothing(tmp_path):
    with pytest.raises(ValueError, match="no kitchen.orders rows up to 2026-11-01, nothing written"):
        export(FakeLegacy(), "kitchen.orders", date(2026, 11, 1), str(tmp_path))
    assert list(tmp_path.iterdir()) == []


@pytest.fixture
def exported(tmp_path, monkeypatch):
    monkeypatch.setattr(bq, "connect", FakeLegacy)
    monkeypatch.setenv("PLATFORM_LANDING_ROOT", str(tmp_path))
    assert export_history.main(["--cut", "2026-12-01"]) == 0
    return tmp_path


def test_the_export_command_writes_every_history_table_or_the_one_named(capsys, exported):
    assert capsys.readouterr().out.splitlines() == [
        f"{exported}/history/2026-12-01/{table}.parquet" for table in HISTORY_TABLES]
    assert export_history.main(["--cut", "2026-12-02", "--table", "kitchen.orders"]) == 0
    assert capsys.readouterr().out.splitlines() == [f"{exported}/history/2026-12-02/kitchen.orders.parquet"]


def load_history(conn):
    assert load_raw.main(["--source", "history", "--cut", "2026-12-01"]) == 0
    return dict(conn.appended)


def test_history_rows_carry_origin_and_cut(exported, warehouse):
    warehouse.last = 0
    appended = load_history(warehouse)
    assert warehouse.roles == ["PLATFORM_LOADER"]
    assert list(appended) == ["RAW.KITCHEN_HISTORY.KITCHENS", "RAW.KITCHEN_HISTORY.ORDERS",
                              "RAW.KITCHEN_HISTORY.DELIVERIES", "RAW.AUDIT.LOAD_LOG"]
    for table in HISTORY_TABLES:
        frame = appended[f"RAW.KITCHEN_HISTORY.{table.split('.')[1].upper()}"]
        assert set(frame["_ORIGIN"]) == {"legacy_export"} and set(frame["_CUT_DATE"]) == {CUT}
        assert set(frame["_SOURCE_FILE"]) == {f"{exported}/history/2026-12-01/{table}.parquet"}
        assert {"_LOADED_AT", "_BATCH_ID"} <= set(frame.columns)
    log = appended["RAW.AUDIT.LOAD_LOG"]
    assert set(log["AS_OF"]) == {CUT} and set(log["SOURCE"]) == {"history"}


def test_a_second_history_load_for_the_same_cut_loads_nothing(warehouse, capsys):
    warehouse.last = 3
    assert load_history(warehouse) == {}
    assert warehouse.queries == [
        "select count(*) from RAW.AUDIT.LOAD_LOG where source = 'history' and as_of = date '2026-12-01'"]
    assert capsys.readouterr().out == "history for cut 2026-12-01 is already loaded, nothing appended\n"


def test_history_orders_have_a_null_phone(exported, warehouse):
    warehouse.last = 0
    orders = load_history(warehouse)["RAW.KITCHEN_HISTORY.ORDERS"]
    assert orders["customer_phone"].isna().all() and len(orders) == 1
    assert "customer_phone" in created_tables()["RAW.KITCHEN_HISTORY.ORDERS"]


def test_history_create_statements_hold_the_exported_columns(exported):
    created = created_tables()
    for table in HISTORY_TABLES:
        frame = pd.read_parquet(f"{exported}/history/2026-12-01/{table}.parquet")
        phone = ["customer_phone"] if table == "kitchen.orders" else []
        assert sorted(created[f"RAW.KITCHEN_HISTORY.{table.split('.')[1].upper()}"]) == sorted(
            [*frame.columns, *phone, "_origin", "_cut_date", "_loaded_at", "_batch_id", "_source_file"])


def test_all_sources_leave_the_history_out(exported, warehouse, monkeypatch):
    monkeypatch.setattr(load_raw, "SOURCES", {"market": load_raw.SOURCES["market"]})
    assert load_raw.main(["--as-of", "2026-12-01"]) == 0
    assert warehouse.appended == []
    assert warehouse.queries == ["select max(as_of) from RAW.AUDIT.LOAD_LOG where source = 'market'"]


@pytest.mark.parametrize("arguments, refusal", [
    (["--source", "files", "--cut", "2026-12-01"], "--cut goes with --source history"),
    (["--source", "all", "--cut", "2026-12-01"], "--cut goes with --source history"),
    (["--source", "history", "--as-of", "2026-12-01"], "--cut goes with --source history"),
    (["--source", "history", "--cut", "2026-12-01", "--as-of", "2026-12-01"], "--as-of: not allowed with argument --cut"),
])
def test_a_cut_goes_with_the_history_source_and_only_with_it(warehouse, capsys, arguments, refusal):
    with pytest.raises(SystemExit) as stopped:
        load_raw.main(arguments)
    assert stopped.value.code == 2 and refusal in capsys.readouterr().err
    assert warehouse.roles == []
