import os

import snowflake.connector
from snowflake.connector.pandas_tools import write_pandas


def connect(role=None):
    conn = snowflake.connector.connect(
        account=os.environ["SNOWFLAKE_ACCOUNT"],
        user=os.environ["SNOWFLAKE_USER"],
        authenticator="SNOWFLAKE_JWT",
        private_key_file=os.environ["SNOWFLAKE_PRIVATE_KEY_PATH"],
        role=role or os.environ.get("SNOWFLAKE_ROLE"),
        warehouse=os.environ.get("SNOWFLAKE_WAREHOUSE"),
    )
    conn.cursor().execute("use secondary roles none")
    return conn


def scalar(conn, sql):
    return conn.cursor().execute(sql).fetchone()[0]


def frame(conn, sql):
    return conn.cursor().execute(sql).fetch_pandas_all()


def append(conn, frame, database, schema, table):
    result = write_pandas(conn, frame, table, database=database, schema=schema, quote_identifiers=False, use_logical_type=True)
    return result.nrows
