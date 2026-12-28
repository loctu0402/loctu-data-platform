import argparse
import json
import sys
from datetime import date

import parity


def why_not(gate):
    for below in reversed(parity.LAYERS[:parity.LAYERS.index(gate)]):
        count = parity.open_lines(below, parity.RESULTS)
        if count is None:
            return f"{below} has no result file"
        if count:
            return f"{below} has {count} open lines"
    missing = parity.missing_models([gate])
    return f"the dbt manifest has no {', '.join(missing)}" if missing else None


def empty_table(gate, lines):
    size, empty = {"raw": ("_keys", 0), "serving": ("value", None)}.get(gate, ("_rows", 0))
    return next((line["table"] for line in lines if line["measure"] == size and line["left"] == line["right"] == empty), None)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Measure one migration gate and write its result file.")
    parser.add_argument("--gate", choices=parity.LAYERS, required=True)
    parser.add_argument("--as-of", type=date.fromisoformat, required=True)
    args = parser.parse_args(argv)
    reason = why_not(args.gate)
    if reason:
        print(f"gate {args.gate} not measured: {reason}")
        return 2
    result = parity.measure(args.gate, args.as_of)
    if not result["tables"]:
        print(f"gate {args.gate} not measured: migration/parity.yml has nothing to compare")
        return 2
    empty = empty_table(args.gate, result["lines"])
    if empty:
        print(f"gate {args.gate} not measured: {empty} is empty on both sides")
        return 2
    meta = parity.result_meta(args.gate, args.as_of)
    parity.RESULTS.mkdir(parents=True, exist_ok=True)
    (parity.RESULTS / f"{args.gate}.json").write_text(json.dumps({"_meta": meta, **result}, indent=2), encoding="utf-8")
    parity.print_findings(result)
    count = len(result["problems"])
    print(f"gate {args.gate}: {result['tables']} tables, {count} open lines, "
          f"{'not closed' if count else 'closed'} for {args.as_of} on {meta['commit']}")
    return 1 if count else 0


if __name__ == "__main__":
    sys.exit(main())
