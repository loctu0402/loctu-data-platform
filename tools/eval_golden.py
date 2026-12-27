import argparse
import json
import os
import re
import sys
from datetime import date, datetime, timezone
from functools import cache
from pathlib import Path

import ports
import sf
import yaml
from kb import CASE_TEMPLATE, KB, MANIFEST, PLACEHOLDER, ROOT, area_names, load_area, load_cases, models

MIN_CASES_PER_METRIC = 2
RESULTS = ROOT / "evals" / "results"
READ = re.compile(r"(?:select|with)\b", re.I)
SECOND_STATEMENT = re.compile(r";|->>|\bprocedure\b", re.I)
REPLY_CONTRACT = """# How to reply

Reply in one of these two ways and write nothing else.

If the files above support an answer, reply with one sql block. It holds one Snowflake statement that starts with select or with and returns one row with one column. Write every table as {gold}.table_name. The data runs through date '{as_of}', which is yesterday. Write that date exactly as shown, work out every other date from it, and never read the clock.

```sql
select ...
```

If the files above do not support an answer, reply with one line:

REFUSE: <one sentence>"""


class TokenCapReached(Exception):
    pass


def strings(value):
    if isinstance(value, dict):
        return [s for v in value.values() for s in strings(v)]
    if isinstance(value, list):
        return [s for v in value for s in strings(v)]
    return [str(value)]


def known_terms(areas):
    return {
        term.lower().replace("_", " "): f"{a.name}/{name}"
        for a in areas
        for name, m in a.metrics.items()
        for term in [name, str(m.meta.get("label")), *map(str, m.meta.get("synonyms") or [])]
    }


def case_problems(rel, case, shape, area, kb_area, models_, terms):
    problems = []
    if set(case) != set(shape):
        problems.append(f"{rel} has keys {sorted(case)}, evals/template_case.yaml has {sorted(shape)}")
        return problems
    rubric = case["rubric"] or {}
    if set(rubric) != set(shape["rubric"]):
        problems.append(f"{rel} rubric has {sorted(rubric)}, the template has {sorted(shape['rubric'])}")
        return problems
    if case["id"] != Path(rel).stem or case["area"] != area:
        problems.append(f"{rel} must carry id {Path(rel).stem} and area {area}")
    clocks = ports.CLOCK.findall(case.get("expected_sql", "") + "\n" + case.get("check_sql", ""))
    if clocks:
        problems.append(f"{rel} reads {', '.join(sorted({clock.lower() for clock in clocks}))}; write date '{{as_of}}' so the case answers for the run's as-of date")
    found = next((PLACEHOLDER.search(s) for s in strings(case) if PLACEHOLDER.search(s)), None)
    if found:
        problems.append(f"{rel} still holds a template placeholder: {found.group()}")
    if case.get("expect_refusal"):
        missing = str(rubric["missing"]).lower()
        if missing in terms:
            problems.append(f"{rel} expects a refusal for '{missing}', which the KB now defines as {terms[missing]}; make it an answerable case")
        return problems
    metric = kb_area.metrics.get(rubric["metric"])
    if not metric:
        problems.append(f"{rel} asks about {rubric['metric']}, which kb/{area} does not define")
    if not rubric["filters"]:
        problems.append(f"{rel} rubric lists no filter; every answer has at least a period")
    reads_gold = set(re.findall(r"\{gold\}\.(\w+)", case["expected_sql"]))
    reads_silver = set(re.findall(r"\{silver\}\.(\w+)", case["check_sql"]))
    if metric and metric.meta["model"] not in reads_gold:
        problems.append(f"{rel} expected_sql does not read {metric.meta['model']}, the model behind {rubric['metric']}")
    if "{silver}" in case["expected_sql"]:
        problems.append(f"{rel} expected_sql reads silver; the answer must come from gold")
    if "{gold}" in case["check_sql"] or not reads_silver:
        problems.append(f"{rel} check_sql must recompute the answer from silver only")
    for name, layer in [(n, "gold") for n in sorted(reads_gold)] + [(n, "silver") for n in sorted(reads_silver)]:
        if models_.get(name, {}).get("schema") != layer:
            problems.append(f"{rel} reads {{{layer}}}.{name}, which is not a {layer} model")
    return problems


def offline_checks(names, models_):
    answer_shape, refusal_shape = yaml.safe_load_all(CASE_TEMPLATE.read_text(encoding="utf-8"))
    every = {n: load_area(n) for n in area_names()}
    terms = known_terms(every.values())
    problems, cases, seen = [], [], {}
    for area in names:
        covered = {name: 0 for name in every[area].metrics}
        refusals = 0
        for cid, (path, case) in load_cases(area).items():
            rel = path.relative_to(ROOT).as_posix()
            if cid in seen:
                problems.append(f"{rel} reuses id {cid} from {seen[cid]}")
            seen[cid] = rel
            shape = refusal_shape if isinstance(case, dict) and case.get("expect_refusal") else answer_shape
            found = case_problems(rel, case or {}, shape, area, every[area], models_, terms)
            problems += found
            cases.append(case)
            if found:
                continue
            if case.get("expect_refusal"):
                refusals += 1
            elif case["rubric"]["metric"] in covered:
                covered[case["rubric"]["metric"]] += 1
        for name, count in sorted(covered.items()):
            if count < MIN_CASES_PER_METRIC:
                problems.append(f"kb/{area}/metrics/{name}.md has {count} golden cases, it needs {MIN_CASES_PER_METRIC}")
        if not refusals:
            problems.append(f"evals/golden/{area} has no case the agent must refuse")
    return cases, problems


def matches(answer, check, tolerance=0.005):
    if answer is None or check is None:
        return False
    if isinstance(answer, str) or isinstance(check, str):
        return answer == check
    return abs(float(answer) - float(check)) <= tolerance * max(1.0, abs(float(check)))


def render(sql, gold, silver, as_of):
    return sql.replace("{gold}", gold).replace("{silver}", silver).replace("{as_of}", str(as_of))


def live_checks(cases, conn, gold, silver, as_of):
    results = []
    for c in cases:
        if c.get("expect_refusal"):
            continue
        answer = sf.scalar(conn, render(c["expected_sql"], gold, silver, as_of))
        check = sf.scalar(conn, render(c["check_sql"], gold, silver, as_of))
        results.append({"id": c["id"], "answer": str(answer), "check": str(check), "pass": matches(answer, check)})
    return results


@cache
def kb_text(area):
    kb_area = load_area(area)
    atoms = [kb_area.index, *kb_area.metrics.values(), *kb_area.tables.values(), *kb_area.gotchas.values()]
    paths = [KB / "rules.md", *(atom.path for atom in atoms)]
    return "\n\n".join(f"File {path.relative_to(ROOT).as_posix()}:\n\n{path.read_text(encoding='utf-8')}" for path in paths)


def agent_prompt(area, question):
    return f"{kb_text(area)}\n\n# Question\n\n{question}\n\n{REPLY_CONTRACT}"


def parse_reply(text):
    blocks = re.findall(r"^```sql\s*\n(.*?)\n```\s*$", text, re.M | re.S)
    refusal = re.search(r"^REFUSE:[ \t]*(\S.*)$", text, re.M)
    if refusal and "```" not in text:
        return {"refusal": refusal[1].strip()}
    if len(blocks) == 1 and text.count("```") == 2 and not refusal:
        sql = blocks[0].strip().removesuffix(";").strip()
        if READ.match(sql) and not SECOND_STATEMENT.search(sql):
            return {"sql": sql}
    return {"invalid": text[:200]}


def schema_link(agent_sql, expected_sql, columns):
    agent_words, expected_words = (set(re.findall(r"\w+", sql.lower())) for sql in (agent_sql, expected_sql))
    agent_tables, expected_tables = columns.keys() & agent_words, columns.keys() & expected_words
    expected_columns = {column for table in expected_tables for column in columns[table]} & expected_words
    return {
        "missing_tables": sorted(expected_tables - agent_tables),
        "extra_tables": sorted(agent_tables - expected_tables),
        "missing_columns": sorted(expected_columns - agent_words),
    }


def agent_checks(cases, ask, run, judge, columns):
    results = []
    for case in cases:
        result = {"id": case["id"], "outcome": "error", "answer": None, "expected": None, "link": None, "facets": None, "reply": None}
        try:
            result["reply"] = ask(agent_prompt(case["area"], case["question"]))
            reply = parse_reply(result["reply"])
            if "invalid" in reply:
                result["outcome"] = "invalid"
            elif case.get("expect_refusal"):
                result["outcome"] = "refusal_held" if "refusal" in reply else "answered_a_refusal"
            elif "refusal" in reply:
                result["outcome"] = "refused"
            else:
                answer, expected = run(reply["sql"]), run(case["expected_sql"])
                result.update(answer=str(answer), expected=str(expected), outcome="match" if matches(answer, expected) else "miss")
        except TokenCapReached:
            break
        except Exception as error:
            result["answer"] = str(error)
        results.append(result)
        if result["outcome"] != "miss":
            continue
        result["link"] = schema_link(reply["sql"], case["expected_sql"], columns)
        if not result["link"]["missing_tables"]:
            try:
                result["facets"] = judge(case, reply["sql"])
            except Exception as error:
                print(f"  - {case['id']}: the judge failed with {type(error).__name__}")
    return results


def as_of_date(value):
    return value if value == "latest" else date.fromisoformat(value)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Eval round: golden cases offline, and against Snowflake with --live.")
    ap.add_argument("--plan", help="plan.json from tools/detect.py; without it every area runs")
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--as-of", type=as_of_date, help="YYYY-MM-DD, or latest for the last day in gold; --live needs it")
    ap.add_argument("--target", default="dev", choices=["dev", "staging", "prod"])
    ap.add_argument("--manifest", default=str(MANIFEST))
    args = ap.parse_args(argv)
    if args.live and not args.as_of:
        ap.error("--live needs --as-of YYYY-MM-DD or latest")
    names = json.loads(Path(args.plan).read_text(encoding="utf-8"))["eval_areas"] if args.plan else area_names()

    cases, problems = offline_checks(names, models(args.manifest))
    for p in problems:
        print(f"  - {p}")
    refusals = sum(1 for c in cases if isinstance(c, dict) and c.get("expect_refusal"))
    metrics = sum(len(load_area(n).metrics) for n in names)
    print(f"eval offline: {len(cases)} cases ({len(cases) - refusals} answerable, {refusals} refusals) over {metrics} metrics in {', '.join(names)}; {len(problems)} problems")
    if problems or not args.live:
        return 1 if problems else 0

    prefix = {
        "dev": f"ANALYTICS_DEV.{os.environ.get('DBT_DEV_SCHEMA', 'dbt_dev')}_",
        "staging": "ANALYTICS_STAGING.analytics_",
        "prod": f"{os.environ.get('DW_DATABASE', 'ANALYTICS')}.",
    }[args.target]
    gold, silver = f"{prefix}gold", f"{prefix}silver"
    conn = sf.connect()
    as_of = sf.scalar(conn, f"select max(date_day) from {gold}.agg_kitchen_daily") if args.as_of == "latest" else args.as_of
    if as_of is None:
        print(f"  - {gold}.agg_kitchen_daily is empty, so it has no latest day; build gold first")
        return 1
    results = live_checks(cases, conn, gold, silver, as_of)
    stamp = datetime.now(timezone.utc)
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / f"{as_of}-{stamp:%Y%m%dT%H%M%S%f}.json").write_text(
        json.dumps({"_meta": {"as_of": str(as_of), "generated_at": stamp.isoformat(), "target": args.target, "areas": names}, "results": results}, indent=2), encoding="utf-8"
    )
    failed = [r for r in results if not r["pass"]]
    for r in failed:
        print(f"  - {r['id']}: gold answers {r['answer']}, silver recomputes {r['check']}")
    print(f"eval live: {len(results) - len(failed)}/{len(results)} cases match an independent recompute from silver on {args.target} for {as_of}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
