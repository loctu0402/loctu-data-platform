import os
from datetime import timedelta

import gspread
import pandas as pd
import psycopg
from fsspec.core import url_to_fs
from psycopg import sql

from generator import PRIMARY_KEYS, local_day, visible_day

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
HISTORY_TABLES = ["kitchen.kitchens", "kitchen.orders", "kitchen.deliveries"]
FILE_TABLES = {"wallet.accounts": "parquet", "wallet.transactions": "parquet", "wallet.daily_rates": "parquet",
               "app.events": "json"}


class AsOfError(Exception):
    pass


def connect(dsn):
    conn = psycopg.connect(dsn)
    conn.execute("set time zone 'UTC'")
    conn.commit()
    return conn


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


def partition_path(root, table, day):
    return f"{root}/{table.replace('.', '/')}/day={day}/part-0.{FILE_TABLES[table]}"


def history_path(root, cut, table):
    return f"{root}/history/{cut}/{table}.parquet"


def read_partition(fs, path):
    with fs.open(path, "rb") as file:
        if path.endswith(".json"):
            return pd.read_json(file, lines=True, dtype={"event_ts": UTC_STAMP})
        return pd.read_parquet(file)


def write_files(frames, root, world):
    written = 0
    for table, frame in frames.items():
        for day, part in frame.sort_values(PRIMARY_KEYS[table]).groupby(visible_day(table, frame, world)):
            part = part.reset_index(drop=True)
            fs, path = url_to_fs(partition_path(root, table, day))
            if fs.exists(path) and read_partition(fs, path).equals(part):
                continue
            fs.makedirs(path.rsplit("/", 1)[0], exist_ok=True)
            with fs.open(path, "wb") as file:
                if FILE_TABLES[table] == "json":
                    part.to_json(file, orient="records", lines=True, date_format="iso", date_unit="us")
                else:
                    part.to_parquet(file, index=False)
            written += 1
    return written


def read_files(root, table, days=None):
    fs, _ = url_to_fs(root)
    if days is None:
        paths = fs.glob(partition_path(root, table, "*"))
        if not paths:
            raise FileNotFoundError(f"no {table} partition under {root}")
    else:
        paths = [partition_path(root, table, day) for day in days]
    frame = pd.concat([read_partition(fs, path) for path in paths])
    return frame.sort_values(PRIMARY_KEYS[table]).reset_index(drop=True)


def trailing_4w_rating(orders, deliveries, as_of):
    rated = deliveries.dropna(subset=["rating"]).merge(orders[["order_id", "kitchen_id"]], on="order_id")
    day = local_day(rated["delivered_at"])
    rows = []
    for sunday in pd.date_range(day.min(), as_of, freq="W-SUN").date:
        window = rated[(day > sunday - timedelta(days=28)) & (day <= sunday)]
        for kitchen_id, ratings in window.groupby("kitchen_id")["rating"]:
            rows.append((sunday - timedelta(days=6), kitchen_id, len(ratings), round(ratings.mean(), 2)))
    return pd.DataFrame(rows, columns=["week_start", "kitchen_id", "rated_deliveries", "avg_rating"])


def as_typed(targets):
    clean = targets.sort_values(["month", "kitchen_id", "platform"]).reset_index(drop=True)
    typed, position = clean.astype(str), clean.index
    typed["month"] = typed["month"].where(position % 5 != 2, pd.to_datetime(clean["month"]).dt.strftime("%d/%m/%Y"))
    typed["platform"] = typed["platform"].where(position % 7 != 1, clean["platform"].str.replace("_", " ").str.title())
    typed["platform"] = typed["platform"].where(position % 5 != 4, " " + clean["platform"].str.upper() + " ")
    typed["target_orders"] = typed["target_orders"].where(position % 7 != 3, clean["target_orders"].map("{:,}".format))
    revenue = clean["target_net_revenue"]
    typed["target_net_revenue"] = typed["target_net_revenue"].where(position % 4 != 0, revenue.map("{:,}".format))
    typed["target_net_revenue"] = typed["target_net_revenue"].where(position % 9 != 5, revenue.map("{:E}".format))
    twice = typed.iloc[[len(typed) // 2]].assign(platform=lambda row: row["platform"].str.upper())
    blank = pd.DataFrame([[""] * len(typed.columns)], columns=typed.columns)
    return pd.concat([typed, twice, blank], ignore_index=True)


def write_tab(frame, sheet):
    values = [list(frame.columns)] + frame.sort_values(list(frame.columns)).astype(str).values.tolist()
    if sheet.get_all_values() == values:
        return False
    sheet.clear()
    sheet.update(values=values, range_name="A1")
    return True


def open_ops_book(sheet_id, scopes=gspread.auth.DEFAULT_SCOPES):
    key_file = os.environ["GOOGLE_APPLICATION_CREDENTIALS"]
    return gspread.service_account(filename=key_file, scopes=scopes).open_by_key(sheet_id)
