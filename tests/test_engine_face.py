import inspect
from unittest.mock import MagicMock

import bq
import pandas as pd
import pytest
import sf


def test_both_engines_show_the_same_read_face():
    for name in ("connect", "scalar", "frame"):
        assert callable(getattr(sf, name)) and callable(getattr(bq, name))
    assert list(inspect.signature(sf.frame).parameters) == list(inspect.signature(bq.frame).parameters) == ["conn", "sql"]


@pytest.fixture
def opened(monkeypatch):
    calls, conn = [], MagicMock()
    monkeypatch.setattr("snowflake.connector.connect", lambda **options: calls.append(options) or conn)
    for name in ("SNOWFLAKE_ACCOUNT", "SNOWFLAKE_USER", "SNOWFLAKE_PRIVATE_KEY_PATH"):
        monkeypatch.setenv(name, "stand-in")
    monkeypatch.delenv("SNOWFLAKE_ROLE", raising=False)
    return calls


def test_no_connection_is_opened_without_a_role(opened):
    with pytest.raises(RuntimeError, match="SNOWFLAKE_ROLE"):
        sf.connect()
    assert opened == []


def test_an_empty_role_variable_is_refused(opened, monkeypatch):
    monkeypatch.setenv("SNOWFLAKE_ROLE", "")
    with pytest.raises(RuntimeError, match="SNOWFLAKE_ROLE"):
        sf.connect()
    assert opened == []


def test_a_connection_takes_its_role_and_key_and_turns_secondary_roles_off(opened, monkeypatch):
    monkeypatch.setenv("SNOWFLAKE_PRIVATE_KEY_PATH", "key.p8")
    conn = sf.connect("R")
    assert [(call["role"], call["authenticator"], call["private_key_file"]) for call in opened] == [("R", "SNOWFLAKE_JWT", "key.p8")]
    conn.cursor().execute.assert_called_once_with("use secondary roles none")


def test_an_append_leaves_names_unquoted_and_keeps_logical_types(monkeypatch):
    write_pandas = MagicMock()
    monkeypatch.setattr(sf, "write_pandas", write_pandas)
    sf.append(MagicMock(), pd.DataFrame({"order_id": ["o1"]}), "RAW", "APP", "EVENTS")
    options = write_pandas.call_args.kwargs
    assert options["quote_identifiers"] is False and options["use_logical_type"] is True


def test_snowflake_columns_come_back_in_lower_case():
    conn = MagicMock()
    conn.cursor().execute().fetch_pandas_all.return_value = pd.DataFrame({"ORDER_ID": ["o1"]})
    assert list(sf.frame(conn, "select order_id from orders").columns) == ["order_id"]


def test_a_scalar_of_a_query_without_rows_is_none():
    conn = MagicMock()
    conn.cursor().execute().fetchone.return_value = None
    assert sf.scalar(conn, "select amount from orders where false") is None


@pytest.mark.parametrize("rows, value", [
    ([(5,)], 5),
    ([], None),
    ([(5,), (6,)], [(5,), (6,)]),
    ([(5, 6)], [(5, 6)]),
])
def test_a_cell_is_one_value_and_a_larger_result_stays_a_list_of_rows(rows, value):
    conn = MagicMock()
    conn.cursor().execute().fetchmany.side_effect = lambda size: rows[:size]
    assert sf.cell(conn, "select amount from orders") == value
