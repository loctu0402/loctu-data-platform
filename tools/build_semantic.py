import argparse
import re
import sys

from kb import KB, ROOT, area_names, load_area, table_rows

OUT = ROOT / "snowflake" / "semantic" / "kitchen_revenue.sql"
STALE = "snowflake/semantic/kitchen_revenue.sql is not what the KB generates; run make semantic and commit the file"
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


def render(kb_root):
    metrics, tables = served(kb_root)
    models = sorted({metric.meta["model"] for metric in metrics})
    logical_tables, relationships, dimensions, measures = [], [], [], []
    for model in models:
        table, own = tables[model], [metric for metric in metrics if metric.meta["model"] == model]
        key, used = primary_key(table), {column for metric in own for column in metric.meta["columns"]}
        meanings = {row[0]: row[2] for row in table_rows(table.section("Columns"))}
        columns = [column for column in meanings if column in used or column in key]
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
        for column in key:
            if column in JOINS:
                relationships.append(f"        {model}_to_{JOINS[column].split()[0]} as {model} ({column}) references {JOINS[column]}")
            else:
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
    for name in DIMENSIONS:
        table = tables[name]
        logical_tables.append(f"        {name} as ANALYTICS.GOLD.{name.upper()}\n            primary key ({', '.join(primary_key(table))})")
        for column, _, meaning in table_rows(table.section("Columns")):
            dimensions.append(f"        {name}.{column} as {name}.{column}\n            comment = {quoted(meaning)}")
    clauses = [clause("tables", logical_tables), clause("relationships", relationships), clause("dimensions", dimensions), clause("metrics", measures)]
    return "create or replace semantic view ANALYTICS.SEMANTIC.KITCHEN_REVENUE\n" + "\n".join(clauses) + (
        "\n    comment = 'Orders, delivery and net revenue of the kitchens, generated from the knowledge base'\n    execute as caller;\n")


def problems(kb_root):
    try:
        text = render(kb_root)
    except ValueError as error:
        return [str(error)]
    return [] if OUT.exists() and OUT.read_text(encoding="utf-8") == text else [STALE]


def main(argv=None):
    ap = argparse.ArgumentParser(description="Writes the semantic view from the metric atoms with serve: semantic.")
    ap.add_argument("--check", action="store_true", help="write nothing and return 1 when the committed file differs")
    args = ap.parse_args(argv)
    if args.check:
        found = problems(KB)
        for problem in found:
            print(problem)
        return 1 if found else 0
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(render(KB), encoding="utf-8", newline="\n")
    print("semantic: wrote snowflake/semantic/kitchen_revenue.sql")
    return 0


if __name__ == "__main__":
    sys.exit(main())
