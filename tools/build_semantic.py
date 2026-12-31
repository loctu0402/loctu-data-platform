import re
import sys
from functools import partial

from generated import file_problems, write_or_check
from kb import KB, ROOT, area_names, column_refs, load_area, table_rows

FOLDER = "snowflake/semantic"
OUT = ROOT / FOLDER
VIEWS = {
    "data_health": ("LOAD_HEALTH", "Days on which a source arrived in full, short or not at all, generated from the knowledge base"),
    "kitchen_ops": ("KITCHEN_REVENUE", "Orders, delivery and net revenue of the kitchens, generated from the knowledge base"),
}
DIMENSIONS = ("dim_date", "dim_kitchen")
JOINS = {"date_day": "dim_date (date_day)", "month": "dim_date (date_day)", "kitchen_id": "dim_kitchen (kitchen_id)"}
TOTAL_ROW = re.compile(r"(\w+) = 'all'")


def served(kb_root):
    metrics, tables = [], {}
    for area in (load_area(name, kb_root) for name in area_names(kb_root)):
        metrics += [metric for metric in area.metrics.values() if metric.meta.get("serve") == "semantic"]
        tables.update(area.tables)
    first = {}
    for metric in metrics:
        if metric.meta["area"] not in VIEWS:
            raise ValueError(f"{metric.name} is in kb/{metric.meta['area']}, and no semantic view serves that area")
        other = first.setdefault(metric.meta["model"], metric)
        if set(metric.meta["filters"]) != set(other.meta["filters"]):
            raise ValueError(f"{metric.name} and {other.name} read {metric.meta['model']} with different filters, and the semantic view reads it once")
    return metrics, tables


def expression(metric):
    numerator, denominator = metric.meta["numerator"], metric.meta["denominator"]
    if metric.meta["type"] == "additive":
        return numerator
    if metric.meta["type"] == "ratio":
        return f"({numerator}) / nullif({denominator}, 0)"
    raise ValueError(f"{metric.name} has type {metric.meta['type']}, which the semantic view cannot express")


def quoted(text):
    return "'" + str(text).replace("\\", "\\\\").replace("'", "''") + "'"


def first_sentence(metric, section):
    match = re.match(r".+?\.(?=\s|$)", metric.section(section), re.S)
    if not match:
        raise ValueError(f"{metric.name} has no sentence with a full stop under {section}")
    return match[0]


def primary_key(table):
    return dict(table_rows(table.section("Essentials")))["Primary key"].split(", ")


def clause(name, entries):
    return f"    {name} (\n" + ",\n".join(entries) + "\n    )"


def file_name(area):
    return f"{VIEWS[area][0].lower()}.sql"


def render(kb_root, area):
    every, tables = served(kb_root)
    metrics = [metric for metric in every if metric.meta["area"] == area]
    models = sorted({metric.meta["model"] for metric in metrics})
    logical_tables, relationships, dimensions, measures, joined = [], [], [], [], set()
    for model in models:
        table, own = tables[model], [metric for metric in metrics if metric.meta["model"] == model]
        key, used = primary_key(table), {column for metric in own for column in metric.meta["columns"]}
        meanings = {row[0]: row[2] for row in table_rows(table.section("Columns"))}
        columns = [column for column in meanings if column in used or column in key]
        measured = {column for metric in own for part in ("numerator", "denominator") for column in column_refs(metric.meta[part])}
        totals = []
        for predicate in own[0].meta["filters"]:
            match = TOTAL_ROW.fullmatch(predicate)
            if not match:
                raise ValueError(f"{own[0].name} filters on {predicate}, which the semantic view cannot express")
            totals.append(f"{match[1]} != 'all'")
        detail = " and ".join(sorted(totals))
        where = f"\n            where {detail}" if detail else ""
        logical_tables.append(
            f"        {model} as (\n            select {', '.join(columns)}\n            from ANALYTICS.GOLD.{model.upper()}{where}\n        )\n"
            f"            primary key ({', '.join(key)})")
        for column in columns:
            if column in key and column in JOINS:
                joined.add(JOINS[column].split()[0])
                relationships.append(f"        {model}_to_{JOINS[column].split()[0]} as {model} ({column}) references {JOINS[column]}")
            elif column not in measured:
                meaning = meanings[column].partition(", or 'all'")[0]
                dimensions.append(f"        {model}.{column} as {model}.{column}\n            comment = {quoted(meaning)}")
        for metric in own:
            comment = first_sentence(metric, "Definition")
            if "month" in key:
                comment += f" {first_sentence(metric, 'Grain and period')} A filter on a day after the first of the month leaves the whole month out."
            formula = re.sub(rf"\b({'|'.join(metric.meta['columns'])})\b", rf"{model}.\1", expression(metric))
            measures.append(
                f"        {model}.{metric.name} as {formula}\n"
                f"            with synonyms = ({', '.join(map(quoted, metric.meta['synonyms']))})\n            comment = {quoted(comment)}")
    for name in (name for name in DIMENSIONS if name in joined):
        table = tables[name]
        logical_tables.append(f"        {name} as ANALYTICS.GOLD.{name.upper()}\n            primary key ({', '.join(primary_key(table))})")
        for column, _, meaning in table_rows(table.section("Columns")):
            dimensions.append(f"        {name}.{column} as {name}.{column}\n            comment = {quoted(meaning)}")
    clauses = [clause("tables", logical_tables), clause("relationships", relationships), clause("dimensions", dimensions), clause("metrics", measures)]
    view, comment = VIEWS[area]
    return f"create or replace semantic view ANALYTICS.SEMANTIC.{view}\n" + "\n".join(clauses) + (
        f"\n    comment = {quoted(comment)}\n    execute as caller;\n")


def problems(kb_root):
    found = [problem for area in VIEWS
             for problem in file_problems(partial(render, area=area), kb_root, OUT / file_name(area), f"{FOLDER}/{file_name(area)}", "semantic")]
    return list(dict.fromkeys(found))


def main(argv=None):
    return max([write_or_check(argv, "Writes the semantic views from the metric atoms with serve: semantic.", partial(render, area=area), KB,
                               OUT / file_name(area), f"{FOLDER}/{file_name(area)}", "semantic") for area in VIEWS])


if __name__ == "__main__":
    sys.exit(main())
