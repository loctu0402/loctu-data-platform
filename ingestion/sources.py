from pathlib import Path

import pandas as pd
import psycopg
from psycopg import sql

from generator import PRIMARY_KEYS

SCHEMA = Path(__file__).with_name("sql") / "schema.sql"
UTC_STAMP = "datetime64[us, UTC]"
DTYPES = {
    "kitchen.kitchens": {"kitchen_id": "str", "city_zone": "str", "opened_on": "object"},
    "kitchen.orders": {
        "order_id": "str", "kitchen_id": "str", "brand": "str", "platform": "str", "ordered_at": UTC_STAMP,
        "subtotal": "float64", "discount": "float64", "status": "str", "customer_phone": "string",
    },
    "kitchen.deliveries": {
        "order_id": "str", "courier_type": "str", "picked_up_at": UTC_STAMP, "delivered_at": UTC_STAMP,
        "distance_km": "float64", "rating": "int64",
    },
}
POSTGRES_TABLES = tuple(DTYPES)


class AsOfError(Exception):
    pass


def connect(dsn):
    conn = psycopg.connect(dsn)
    conn.execute("set time zone 'UTC'")
    conn.commit()
    return conn


def ensure_schema(conn):
    conn.execute(SCHEMA.read_text(encoding="utf-8"))


def identifiers(names):
    return sql.SQL(", ").join(map(sql.Identifier, names))


def upsert(conn, table, frame):
    target = sql.Identifier(*table.split("."))
    keys = PRIMARY_KEYS[table]
    columns = identifiers(frame.columns)
    values = [sql.Identifier(c) for c in frame.columns if c not in keys]
    merge = sql.SQL(
        "insert into {target} as t ({columns}) select {columns} from stage "
        "on conflict ({keys}) do update set {updates} where ({old}) is distinct from ({new})"
    ).format(
        target=target,
        columns=columns,
        keys=identifiers(keys),
        updates=sql.SQL(", ").join(sql.SQL("{0} = excluded.{0}").format(v) for v in values),
        old=sql.SQL(", ").join(sql.SQL("t.{}").format(v) for v in values),
        new=sql.SQL(", ").join(sql.SQL("excluded.{}").format(v) for v in values),
    )
    with conn.cursor() as cur:
        cur.execute(sql.SQL("create temp table stage (like {}) on commit drop").format(target))
        with cur.copy(sql.SQL("copy stage ({}) from stdin").format(columns)) as copy:
            for row in frame.itertuples(index=False):
                copy.write_row(row)
        written = cur.execute(merge).rowcount
        cur.execute("drop table stage")
    return written


def read_table(conn, table):
    dtypes = DTYPES[table]
    query = sql.SQL("select {} from {} order by {}").format(
        identifiers(dtypes), sql.Identifier(*table.split(".")), identifiers(PRIMARY_KEYS[table]))
    return pd.DataFrame(conn.execute(query).fetchall(), columns=list(dtypes)).astype(dtypes)


def read_frontier(conn):
    row = conn.execute("select as_of from story.state").fetchone()
    return row[0] if row else None


def write_frontier(conn, as_of):
    conn.execute(
        "insert into story.state (as_of) values (%s) "
        "on conflict (id) do update set as_of = excluded.as_of, updated_at = now()",
        (as_of,),
    )
