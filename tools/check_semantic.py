import argparse
import math
import sys
from datetime import date

import sf
from build_semantic import VIEWS, expression, primary_key, problems as view_problems, served
from kb import KB


def problems(pairs):
    return [f"{metric}: semantic view {view} against gold {gold}" for metric, view, gold in pairs if not math.isclose(view, gold)]


def main(argv=None):
    ap = argparse.ArgumentParser(description="Compares each metric of the semantic views with gold, for the month of the as-of up to that day.")
    ap.add_argument("--as-of", type=date.fromisoformat, required=True, help="YYYY-MM-DD, the as-of of the last build")
    args = ap.parse_args(argv)
    stale = view_problems(KB)
    if stale:
        print(f"  - {stale[0]}")
        return 1
    period = f"between date '{args.as_of.replace(day=1)}' and date '{args.as_of}'"
    metrics, tables = served(KB)
    conn = sf.connect()

    view, gold = {}, {}
    for area, (name, _) in VIEWS.items():
        own = [metric for metric in metrics if metric.meta["area"] == area]
        selected = ", ".join(f"agg({metric.meta['model']}.{metric.name}) as {metric.name}" for metric in own)
        row = sf.frame(conn, f"select {selected} from ANALYTICS.SEMANTIC.{name} where dim_date.date_day {period}")
        view.update({metric.name: float(row[metric.name][0]) for metric in own})
    for model in sorted({metric.meta["model"] for metric in metrics}):
        own = [metric for metric in metrics if metric.meta["model"] == model]
        selected = ", ".join(f"{expression(metric)} as {metric.name}" for metric in own)
        conditions = " and ".join([f"{primary_key(tables[model])[0]} {period}", *own[0].meta["filters"]])
        row = sf.frame(conn, f"select {selected} from ANALYTICS.GOLD.{model} where {conditions}")
        gold.update({metric.name: float(row[metric.name][0]) for metric in own})

    found = problems([(metric.name, view[metric.name], gold[metric.name]) for metric in metrics])
    for problem in found:
        print(f"  - {problem}")
    print(f"semantic: {len(metrics)} metrics compared for {args.as_of.replace(day=1)} to {args.as_of}; {len(found)} problems")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
