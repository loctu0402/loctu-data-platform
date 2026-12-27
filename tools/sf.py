import os

import snowflake.connector
from snowflake.connector.pandas_tools import write_pandas


def connect(role=None):
    role = role or os.environ.get("SNOWFLAKE_ROLE")
    if not role:
        raise RuntimeError("SNOWFLAKE_ROLE is empty: set it or pass a role")
    conn = snowflake.connector.connect(
        account=os.environ["SNOWFLAKE_ACCOUNT"],
        user=os.environ["SNOWFLAKE_USER"],
        authenticator="SNOWFLAKE_JWT",
        private_key_file=os.environ["SNOWFLAKE_PRIVATE_KEY_PATH"],
        role=role,
        warehouse=os.environ.get("SNOWFLAKE_WAREHOUSE"),
    )
    conn.cursor().execute("use secondary roles none")
    return conn


def scalar(conn, sql):
    row = conn.cursor().execute(sql).fetchone()
    return row[0] if row else None


def cell(conn, sql):
    rows = conn.cursor().execute(sql).fetchmany(2)
    if not rows:
        return None
    return rows[0][0] if len(rows) == 1 and len(rows[0]) == 1 else rows


def frame(conn, sql):
    return conn.cursor().execute(sql).fetch_pandas_all().rename(columns=str.lower)


def append(conn, frame, database, schema, table):
    result = write_pandas(conn, frame, table, database=database, schema=schema, quote_identifiers=False, use_logical_type=True)
    return result.nrows
