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
    calls = []
    monkeypatch.setattr("snowflake.connector.connect", lambda **options: calls.append(options))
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


def test_snowflake_columns_come_back_in_lower_case():
    conn = MagicMock()
    conn.cursor().execute().fetch_pandas_all.return_value = pd.DataFrame({"ORDER_ID": ["o1"]})
    assert list(sf.frame(conn, "select order_id from orders").columns) == ["order_id"]
