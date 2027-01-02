from datetime import date

import duckdb
import jinja2
import pandas as pd
from conftest import ROOT, SHORT

from generator import PLATFORMS, build_world, slice_window
from sources import as_typed

DBT = ROOT / "dbt"
KEY = ["month", "kitchen_id", "platform"]


def clean_targets():
    return slice_window(build_world(SHORT), None, date(2026, 12, 9))["targets.monthly"]


def staged(typed):
    raw = typed.assign(_loaded_at=pd.Timestamp("2026-12-10", tz="UTC"), _source_file="as_of=2026-12-09.json")
    macro = (DBT / "macros" / "dedupe.sql").read_text(encoding="utf-8")
    model = (DBT / "models" / "silver" / "ops" / "stg_ops__monthly_targets.sql").read_text(encoding="utf-8")
    con = duckdb.connect()
    con.register("raw_targets", raw)
    return con.execute(jinja2.Template(macro + model).render(source=lambda schema, table: "raw_targets")).df()


def test_the_tab_holds_each_fault_a_hand_typed_sheet_has():
    clean = clean_targets()
    typed = as_typed(clean)
    assert typed["month"].str.fullmatch(r"\d{2}/\d{2}/\d{4}").any()
    assert (~typed["platform"].isin([*PLATFORMS, ""])).sum() >= 2 and typed["platform"].str.startswith(" ").any()
    assert typed["target_orders"].str.contains(",").any() and typed["target_net_revenue"].str.contains(",").any()
    assert typed["target_net_revenue"].str.contains("E+", regex=False).any()
    assert (typed == "").all(axis=1).sum() == 1 and len(typed) == len(clean) + 2


def test_staging_reads_the_typed_tab_back_as_the_targets_it_was_typed_from():
    clean = clean_targets().sort_values(KEY).reset_index(drop=True)
    out = staged(as_typed(clean)).sort_values(KEY).reset_index(drop=True)
    assert list(out.columns) == list(clean.columns) and len(out) == len(clean)
    assert list(out["month"].dt.date) == list(clean["month"])
    assert out[["kitchen_id", "platform"]].equals(clean[["kitchen_id", "platform"]])
    assert list(out["target_orders"]) == list(clean["target_orders"])
    assert list(out["target_net_revenue"].astype("int64")) == list(clean["target_net_revenue"])


def test_a_cell_that_holds_no_number_or_date_is_left_empty():
    typed = as_typed(clean_targets()).head(2).assign(month=["2026-12-01", "December"], target_orders=["n/a", "12"])
    out = staged(typed).sort_values("target_orders", na_position="first")
    assert out["target_orders"].isna().tolist() == [True, False] and out["month"].isna().tolist() == [False, True]
