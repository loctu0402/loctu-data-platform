import argparse
import json
import math
import os
import sys
from datetime import date, datetime, timedelta, timezone
from functools import cache
from pathlib import Path

import pandas as pd
import yaml

import bq
import sf
from kb import ROOT, git_files, models

CONFIG = ROOT / "migration" / "parity.yml"
RESULTS = ROOT / "migration" / "results"
LAYERS = ["raw", "one_to_one", "layered", "serving"]
STREAK_LAYERS = ["raw", "one_to_one", "layered"]
CLEAN_DAYS = 14
FLOAT_NOISE = {"rel_tol": 1e-12, "abs_tol": 0.0001}
MEASURES = {
    "distinct": "count(distinct cast({column} as string)) as {column}",
    "sum": "round(sum({column}), 4) as {column}",
    "count_true": "sum(case when {column} then 1 else 0 end) as {column}",
}


def load_config(path: Path) -> list[dict]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def slice_columns(row):
    return [row["day_column"], *row.get("split_by", [])] if "day_column" in row else []


def checksum_sql(relation: str, row: dict) -> str:
    key = ", '|', ".join(f"cast({column} as string)" for column in row["key"])
    measures = [MEASURES[kind].format(column=column) for column, kind in row["compared_columns"].items()]
    split = slice_columns(row)
    labels = "".join(f"cast({column} as string) as _by_{column}, " for column in split)
    group = f" group by {', '.join(f'_by_{column}' for column in split)}" if split else ""
    return f"select {labels}count(*) as _rows, count(distinct concat({key})) as _keys, {', '.join(measures)} from {relation}{group}"


def keys_sql(relations: list[str], key: str) -> str:
    loaded = " union all ".join(f"select {key} from {relation}" for relation in relations)
    return f"with loaded_keys as ({loaded}) select count(distinct {key}) as _keys from loaded_keys"


@cache
def connection(engine):
    return sf.connect("PLATFORM_TRANSFORMER") if engine is sf else bq.connect()


@cache
def read_rows(engine, sql):
    return engine.frame(connection(engine), sql).to_dict("records")


def typed(value, kind):
    if pd.isna(value):
        return None
    return float(value) if kind == "sum" else int(value)


def checksums(engine, relation, row):
    return {"|".join(str(values[f"_by_{column}"]) for column in slice_columns(row)): {
        name: typed(value, row["compared_columns"].get(name)) for name, value in values.items() if not name.startswith("_by_")}
        for values in read_rows(engine, checksum_sql(relation, row))}


def key_count(engine, relations, row):
    [key] = row["key"]
    [values] = read_rows(engine, keys_sql(relations, key))
    return {"": {"_keys": int(values["_keys"])}}


def served_number(engine, sql, as_of):
    [values] = read_rows(engine, sql.format(as_of=as_of))
    [value] = values.values()
    return {"": {"value": typed(value, "sum")}}


def table_name(row):
    if row["layer"] == "serving":
        return f"{row['reader']}.{row['name']}"
    return row["legacy_table"] if row["layer"] == "raw" else row["target_model"].removeprefix("one_to_one__")


def missing_models(layers):
    rows = [row for row in load_config(CONFIG) if row["layer"] in layers and row["layer"] in ("one_to_one", "layered") and row["legacy_table"]]
    needed = {row["target_model"] for row in rows}
    needed |= {row["legacy_table"] for row in rows if row["layer"] == "layered"}
    return sorted(needed - set(models())) if needed else []


def collect(rows: list[dict], as_of: date) -> tuple[dict, dict]:
    rows = [row for row in rows if row["legacy_sql" if row["layer"] == "serving" else "legacy_table"]]
    catalog = models() if any(row["layer"] in ("one_to_one", "layered") for row in rows) else {}

    def relation(model):
        return f"{os.environ['DW_DATABASE']}.{catalog[model]['schema']}.{model}"

    left, right = {}, {}
    for row in rows:
        table = table_name(row)
        if row["layer"] == "raw":
            target = row["target_model"]
            left[table] = key_count(bq, [row["legacy_table"]], row)
            right[table] = key_count(sf, target if isinstance(target, list) else [target], row)
        elif row["layer"] == "one_to_one":
            left[table] = checksums(bq, row["legacy_table"], row)
            right[table] = checksums(sf, relation(row["target_model"]), row)
        elif row["layer"] == "layered":
            left[table] = checksums(sf, relation(row["legacy_table"]), row)
            right[table] = checksums(sf, relation(row["target_model"]), row)
        else:
            left[table] = served_number(bq, row["legacy_sql"], as_of)
            right[table] = served_number(sf, row["target_sql"], as_of)
    return left, right


def differences(left, right):
    lines = []
    for label in sorted(left.keys() | right.keys()):
        measures, others = left.get(label, {}), right.get(label, {})
        for name in measures or others:
            value, other = measures.get(name), others.get(name)
            is_sum = isinstance(value, float) and isinstance(other, float)
            if value != other and not (is_sum and math.isclose(value, other, **FLOAT_NOISE)):
                lines.append({"slice": label, "measure": name, "left": value, "right": other})
    return lines


def compare(left: dict, right: dict) -> list[str]:
    problems = []
    for table, slices in left.items():
        for line in differences(slices, right[table]):
            label, name = line["slice"], line["measure"]
            place = f"{table}[{label}]" if label else table
            if label in slices and label in right[table]:
                problems.append(f"{place}.{name}: {line['left']} against {line['right']}")
            elif name == "_rows":
                problems.append(f"{place}: on the {'legacy' if label in slices else 'target'} side only")
    return problems


def by_domain(problems: list[str], domains: dict[str, str]) -> dict[str, list[str]]:
    grouped = {domain: [] for domain in domains.values()}
    for problem in problems:
        place = problem.split(": ")[0]
        table = place.split("[")[0] if "[" in place else place.rsplit(".", 1)[0]
        grouped[domains[table]].append(problem)
    return grouped


def measure(layer: str, as_of: date) -> dict:
    rows = [row for row in load_config(CONFIG) if row["layer"] == layer]
    left, right = collect(rows, as_of)
    lines, problems, domains = [], [], {}
    for row in rows:
        table = table_name(row)
        if table not in left:
            continue
        domains[table] = row["domain"]
        slices, others = left[table], right[table]
        if layer in ("raw", "serving"):
            lines += [{"table": table, "measure": name, "left": value, "right": others[""][name]} for name, value in slices[""].items()]
        else:
            left_rows, right_rows = (sum(measures["_rows"] for measures in side.values()) for side in (slices, others))
            lines += [{"table": table, "measure": "_rows", "left": left_rows, "right": right_rows},
                      {"table": table, "measure": "_slices", "left": len(slices), "right": len(others)}]
            lines += [{"table": table, **line} for line in differences(slices, others)]
        known = {difference["column"] for difference in row.get("known_differences", [])}
        unexplained = {label: {name: value for name, value in measures.items() if name not in known} for label, measures in slices.items()}
        problems += compare({table: unexplained}, right)
    dated = [table_name(row) for row in rows if "day_column" in row]
    data_through = {name: max((label.split("|")[0] for table in dated for label in side[table]), default=None)
                    for name, side in (("left", left), ("right", right))} if dated else None
    target_only = {table_name(row): row["known_differences"][0]["reason"] for row in rows if layer == "serving" and not row["legacy_sql"]}
    return {"tables": len(left), "lines": lines, "problems": problems, "domains": by_domain(problems, domains), "target_only": target_only,
            "data_through": data_through}


def empty_table(gate, lines):
    size, empty = {"raw": ("_keys", 0), "serving": ("value", None)}.get(gate, ("_rows", 0))
    return next((line["table"] for line in lines if line["measure"] == size and line["left"] == line["right"] == empty), None)


def off_day(result, as_of):
    for side, name in (("left", "legacy"), ("right", "target")):
        if result["data_through"] and result["data_through"][side] != str(as_of):
            latest = result["data_through"][side]
            return f"the {name} side holds {f'data through {latest}' if latest else 'no data'}"
    return None


def print_findings(result):
    for domain, problems in result["domains"].items():
        for problem in problems:
            print(f"  - {domain}: {problem}")
    for name, reason in result["target_only"].items():
        print(f"  - target only, not compared: {name}. {reason}")


def result_meta(key, as_of):
    return {
        "schema_version": 1,
        "key": key,
        "as_of": str(as_of),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source": CONFIG.relative_to(ROOT).as_posix(),
        "commit": os.environ.get("PLATFORM_COMMIT") or git_files("rev-parse", "--short", "HEAD")[0],
    }


def open_lines(layer: str, results: Path) -> int | None:
    path = results / f"{layer}.json"
    return len(json.loads(path.read_text(encoding="utf-8"))["problems"]) if path.exists() else None


def day_file(day, number):
    return RESULTS / "daily" / (f"{day}.r{number}.json" if number else f"{day}.json")


def last_rerun(day):
    return len(list((RESULTS / "daily").glob(f"{day}.r*.json")))


def measure_day(as_of, rerun):
    closed = [layer for layer in LAYERS if open_lines(layer, RESULTS) == 0]
    if not closed:
        print(f"day {as_of} not measured: no gate is closed")
        return 2
    path = day_file(as_of, 0)
    if path.exists():
        if not rerun:
            print(f"day {as_of} not measured: {path.name} exists, pass --rerun to measure it again")
            return 2
        path = day_file(as_of, last_rerun(as_of) + 1)
    missing = missing_models(closed)
    if missing:
        print(f"day {as_of} not measured: the dbt manifest has no {', '.join(missing)}")
        return 2
    layers = {layer: measure(layer, as_of) for layer in closed}
    for layer, result in layers.items():
        empty = empty_table(layer, result["lines"])
        if empty:
            print(f"day {as_of} not measured: in {layer}, {empty} is empty on both sides")
            return 2
        reason = off_day(result, as_of)
        if reason:
            print(f"day {as_of} not measured: in {layer}, {reason}")
            return 2
    meta = result_meta(path.stem, as_of)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as file:
        json.dump({"_meta": meta, "layers": layers}, file, indent=2)
    for layer, result in layers.items():
        print_findings(result)
        print(f"{layer}: {result['tables']} tables, {len(result['problems'])} open lines")
    print(f"day {as_of} written to {path.name}")
    return 1 if any(result["problems"] for result in layers.values()) else 0


def clean_domains(day):
    path = day_file(day, last_rerun(day))
    if not path.exists():
        return set()
    layers = json.loads(path.read_text(encoding="utf-8"))["layers"]
    if not set(STREAK_LAYERS) <= set(layers):
        return set()
    measured = set.intersection(*(set(layers[layer]["domains"]) for layer in STREAK_LAYERS))
    return measured - {domain for layer in layers.values() for domain, problems in layer["domains"].items() if problems}


def streaks(domains, last_day):
    days = dict.fromkeys(sorted(domains), 0)
    running, day = set(domains), last_day
    while running:
        running &= clean_domains(day)
        for domain in running:
            days[domain] += 1
        day -= timedelta(days=1)
    return days


def print_streaks(last_day):
    days = streaks({row["domain"] for row in load_config(CONFIG)}, last_day)
    for domain, count in days.items():
        print(f"{domain}: {count} clean days in a row up to {last_day}")
    return 0 if min(days.values()) >= CLEAN_DAYS else 1


def recheck(row, as_of):
    stored = row["legacy_table"]
    rerun = f"recheck.{stored.split('.')[1]}"
    problems = compare({stored: checksums(bq, stored, row)}, {stored: checksums(bq, rerun, row)})
    for problem in problems:
        print(f"  - {problem}")
    print(f"recheck of {stored} against {rerun} for {as_of}: {len(problems)} differences")
    return 1 if problems else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="Compare the legacy pipeline with the target for one as-of day.")
    parser.add_argument("--as-of", type=date.fromisoformat, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--rerun", action="store_true", help="measure a day again and keep its first file")
    mode.add_argument("--streak", action="store_true", help="count the clean days in a row up to --as-of")
    mode.add_argument("--recheck", metavar="LEGACY_TABLE", help="compare a stored legacy table with its rerun in the dataset recheck")
    args = parser.parse_args(argv)
    if args.streak:
        return print_streaks(args.as_of)
    if args.recheck:
        rows = {row["legacy_table"]: row for row in load_config(CONFIG) if row["layer"] == "one_to_one"}
        if args.recheck not in rows:
            parser.error(f"--recheck takes one of {', '.join(sorted(rows))}")
        return recheck(rows[args.recheck], args.as_of)
    return measure_day(args.as_of, args.rerun)


if __name__ == "__main__":
    sys.exit(main())
