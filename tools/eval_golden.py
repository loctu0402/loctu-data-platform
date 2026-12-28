import argparse
import json
import os
import re
import sys
from datetime import date, datetime, timezone
from functools import cache
from numbers import Number
from pathlib import Path

import ports
import sf
import yaml
from kb import CASE_TEMPLATE, KB, MANIFEST, PLACEHOLDER, ROOT, area_names, git_files, load_area, load_cases, models
from sqlfluff.core import FluffConfig, Linter

MIN_CASES_PER_METRIC = 2
RESULTS = ROOT / "evals" / "results"
TOKEN_CAP = 500000
MAX_REPLY_TOKENS = 16000
READ = re.compile(r"(?:select|with)\b", re.I)
NOT_ONE_READ = re.compile(r";|->>|--|//|/\*|#|\b(?:insert|update|delete|merge|into|procedure)\b", re.I)
NOT_GOLD = re.compile(r"""\{silver\}|[@$"]|gold_schema|sqlfluff|\b(?:at|before|table|identifier|result_scan|nextval|setvariable|ai_\w+)\b""", re.I)
SNOWFLAKE_SQL = Linter(config=FluffConfig(overrides={"dialect": "snowflake", "templater": "raw"}))
STOPS = {
    "no_privilege": "PLATFORM_ANALYST lacks a privilege",
    "no_credits": "the resource monitor of the warehouse is exhausted",
    "session_expired": "the session on the warehouse has expired",
}
QUESTION_HEADING = "\n\n# Question\n\n"
REPLY_CONTRACT = """# How to reply

Reply in one of these two ways and write nothing else.

If the files above support an answer, reply with one sql block. It holds one Snowflake statement that starts with select or with and returns one row with one column. Read only gold tables and write each as {gold}.table_name, and write no comments, no double quotes and no dollar signs. Do not use the words at and before, not even as a name. The data runs through date '{as_of}', which is yesterday. Write that date exactly as shown, work out every other date from it, and never read the clock.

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


def matches(answer, check, tolerance=0.005, smallest=0.0001):
    if answer is None or check is None:
        return False
    if not (isinstance(answer, Number) and isinstance(check, Number)):
        return answer == check
    difference = round(abs(float(answer) - float(check)), 10)
    return difference <= max(tolerance * abs(float(check)), smallest)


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
    return f"{kb_text(area)}{QUESTION_HEADING}{question}\n\n{REPLY_CONTRACT}"


def reads_only_gold(sql):
    if NOT_GOLD.search(sql) or ports.CLOCK.search(sql):
        return False
    parsed = SNOWFLAKE_SQL.parse_string(render(sql, "gold_schema", "", "2026-12-01"))
    if parsed.violations:
        return False
    sources = {source.segments[0].get_type() for source in parsed.tree.recursive_crawl("table_expression")}
    if not sources <= {"table_reference", "bracketed"}:
        return False
    with_names = {query.segments[0].raw.lower() for query in parsed.tree.recursive_crawl("common_table_expression")}
    tables = {table.raw.lower() for table in parsed.tree.recursive_crawl("table_reference")}
    functions = {function.raw for function in parsed.tree.recursive_crawl("function_name")}
    if any("." in name or ports.CLOCK.search(f"{name}()") for name in functions):
        return False
    return all(table in with_names or re.fullmatch(r"gold_schema\.\w+", table) for table in tables)


def parse_reply(text):
    blocks = re.findall(r"^```sql\s*\n(.*?)\n```\s*$", text, re.M | re.S)
    refusal = re.search(r"^REFUSE:[ \t]*(\S.*)$", text, re.M)
    if refusal and "```" not in text:
        return {"refusal": refusal[1].strip()}
    if len(blocks) == 1 and text.count("```") == 2 and not refusal:
        sql = blocks[0].strip().removesuffix(";").strip()
        if READ.match(sql) and not NOT_ONE_READ.search(sql) and reads_only_gold(sql):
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
        step = "the model call"
        try:
            result["reply"] = ask(agent_prompt(case["area"], case["question"]))
            step = "the reading of the reply"
            reply = parse_reply(result["reply"])
            if "invalid" in reply:
                result["outcome"] = "invalid"
            elif case.get("expect_refusal"):
                result["outcome"] = "refusal_held" if "refusal" in reply else "answered_a_refusal"
            elif "refusal" in reply:
                result["outcome"] = "refused"
            else:
                step = "the agent's query"
                answer = run(reply["sql"])
                step = "the expected query"
                expected = run(case["expected_sql"])
                result.update(answer=str(answer), expected=str(expected), outcome="match" if matches(answer, expected) else "miss")
        except TokenCapReached:
            break
        except Exception as error:
            result["answer"] = f"{step} failed: {error}"
            if step.endswith("query"):
                refusal = re.search(r"(?:(?:Object|View|Function) '([^']+)' does not exist or )?not authorized|Insufficient privileges", str(error))
                if "resource monitor" in str(error).lower():
                    result["outcome"] = "no_credits"
                elif re.search(r"session expired|session no longer exists|must authenticate again", str(error), re.I):
                    result["outcome"] = "session_expired"
                elif refusal and (not refusal[1] or ("." in refusal[1] and refusal[1].split(".")[-1].lower() in columns)):
                    result["outcome"] = "no_privilege"
        results.append(result)
        if result["outcome"] in STOPS:
            break
        if result["outcome"] != "miss":
            continue
        result["link"] = schema_link(reply["sql"], case["expected_sql"], columns)
        if not result["link"]["missing_tables"]:
            try:
                result["facets"] = judge(case, reply["sql"])
            except TokenCapReached:
                break
            except Exception as error:
                print(f"  - {case['id']}: the judge failed with {type(error).__name__}")
    return results


def model_calls(model, token_cap):
    import anthropic

    client = anthropic.Anthropic()
    tokens = {"input": 0, "cache_write": 0, "cache_read": 0, "output": 0}

    def send(content, **options):
        if sum(tokens.values()) > token_cap:
            raise TokenCapReached
        response = client.messages.create(model=model, max_tokens=MAX_REPLY_TOKENS, messages=[{"role": "user", "content": content}], **options)
        tokens["input"] += response.usage.input_tokens
        tokens["cache_write"] += response.usage.cache_creation_input_tokens or 0
        tokens["cache_read"] += response.usage.cache_read_input_tokens or 0
        tokens["output"] += response.usage.output_tokens
        if response.stop_reason != "end_turn":
            raise RuntimeError(f"the model stopped with {response.stop_reason}")
        return "".join(block.text for block in response.content if block.type == "text")

    def ask(prompt):
        kb_part, heading, question_part = prompt.partition(QUESTION_HEADING)
        return send([
            {"type": "text", "text": kb_part, "cache_control": {"type": "ephemeral"}},
            {"type": "text", "text": heading + question_part},
        ])

    def judge(case, agent_sql):
        facets = ["metric", "filters", "grain", "aggregation"]
        schema = {"type": "object", "properties": {facet: {"type": "boolean"} for facet in facets}, "required": facets, "additionalProperties": False}
        prompt = (
            "A query was written to answer the question below, and its answer differs from the answer of the expected query. "
            "For each part of the rubric, say whether the query holds to it.\n\n"
            f"Question: {case['question']}\n\nRubric:\n{yaml.safe_dump(case['rubric'], sort_keys=False)}\n"
            f"Expected query:\n{case['expected_sql']}\nQuery to judge:\n{agent_sql}"
        )
        return json.loads(send(prompt, output_config={"format": {"type": "json_schema", "schema": schema}}))

    return ask, judge, tokens


def write_results(name, meta, results):
    stamp = datetime.now(timezone.utc)
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / f"{name}-{stamp:%Y%m%dT%H%M%S%f}.json").write_text(
        json.dumps({"_meta": {**meta, "generated_at": stamp.isoformat()}, "results": results}, indent=2), encoding="utf-8"
    )


def agent_round(cases, columns, conn, gold, as_of, target, token_cap):
    kb_commit = git_files("log", "-1", "--format=%h", "--", "kb")[0]
    if git_files("status", "--porcelain", "--", "kb"):
        kb_commit += " with uncommitted changes"
    model = os.environ["AGENT_MODEL"]
    ask, judge, tokens = model_calls(model, token_cap)
    in_turn = sorted(cases, key=lambda c: c["id"][1:])
    results = agent_checks(in_turn, ask, lambda sql: sf.cell(conn, render(sql, gold, "{silver}", as_of)), judge, columns)
    write_results(f"agent-{as_of}", {"as_of": str(as_of), "target": target, "model": model, "kb_commit": kb_commit, "tokens": tokens}, results)

    for r in results:
        if r["outcome"] in ("match", "refusal_held"):
            continue
        line = r["outcome"].replace("_", " ")
        if r["outcome"] in ("error", *STOPS):
            line += ", the message is in the result file"
        if r["outcome"] == "miss":
            line += f", the agent answers {r['answer']} and the case expects {r['expected']}"
            not_held = [facet for facet, held in (r["facets"] or {}).items() if not held]
            for name, found in {**r["link"], "not_held": not_held}.items():
                line += f", {name.replace('_', ' ')}: {', '.join(found)}" if found else ""
        print(f"  - {r['id']}: {line}")
    outcomes = [r["outcome"] for r in results]
    refusals = sum(1 for c in cases if c.get("expect_refusal"))
    ending = ""
    stopped = [STOPS[outcome] for outcome in outcomes if outcome in STOPS]
    if stopped:
        ending = f"; stopped because {stopped[0]}"
    elif sum(tokens.values()) > token_cap:
        ending = f"; passed the cap of {token_cap} tokens"
    if ending:
        ending += f", {len(cases) - len(results)} cases not asked"
    print(f"eval agent: {outcomes.count('match')}/{len(cases) - refusals} answers match, {outcomes.count('refusal_held')}/{refusals} refusals held on {target} for {as_of}; model {model}{ending}")
    return 1 if ending or set(outcomes) == {"error"} else 0


def as_of_date(value):
    return value if value == "latest" else date.fromisoformat(value)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Eval round: golden cases offline, against Snowflake with --live, and answered by a model with --agent.")
    ap.add_argument("--plan", help="plan.json from tools/detect.py; without it every area runs")
    stage = ap.add_mutually_exclusive_group()
    stage.add_argument("--live", action="store_true")
    stage.add_argument("--agent", action="store_true", help="a model answers each case from the KB; needs --as-of, --target, ANTHROPIC_API_KEY and AGENT_MODEL")
    ap.add_argument("--as-of", type=as_of_date, help="YYYY-MM-DD, or latest for the last day in gold; --live and --agent need it")
    ap.add_argument("--target", choices=["dev", "staging", "prod"], help="the build to read, dev without it; --agent needs staging or prod")
    ap.add_argument("--manifest", default=str(MANIFEST))
    args = ap.parse_args(argv)
    if args.live and not args.as_of:
        ap.error("--live needs --as-of YYYY-MM-DD or latest")
    if args.agent and not (args.as_of and args.target):
        ap.error("--agent needs --as-of YYYY-MM-DD or latest, and --target")
    if args.agent and args.target == "dev":
        ap.error("--agent cannot read dev: PLATFORM_ANALYST has no grant on ANALYTICS_DEV, whose tables hold full phone numbers; use --target staging or prod")
    target = args.target or "dev"
    names = json.loads(Path(args.plan).read_text(encoding="utf-8"))["eval_areas"] if args.plan else area_names()

    models_ = models(args.manifest)
    cases, problems = offline_checks(names, models_)
    for p in problems:
        print(f"  - {p}")
    refusals = sum(1 for c in cases if isinstance(c, dict) and c.get("expect_refusal"))
    metrics = sum(len(load_area(n).metrics) for n in names)
    print(f"eval offline: {len(cases)} cases ({len(cases) - refusals} answerable, {refusals} refusals) over {metrics} metrics in {', '.join(names)}; {len(problems)} problems")
    if problems or not (args.live or args.agent):
        return 1 if problems else 0

    prefix = {
        "dev": f"ANALYTICS_DEV.{os.environ.get('DBT_DEV_SCHEMA', 'dbt_dev')}_",
        "staging": "ANALYTICS_STAGING.analytics_",
        "prod": f"{os.environ.get('DW_DATABASE', 'ANALYTICS')}.",
    }[target]
    gold, silver = f"{prefix}gold", f"{prefix}silver"
    if args.agent:
        token_cap = os.environ.get("AGENT_TOKEN_CAP") or str(TOKEN_CAP)
        wrong = [f"{name} is empty, and --agent needs it" for name in ("ANTHROPIC_API_KEY", "AGENT_MODEL") if not os.environ.get(name)]
        if not token_cap.isdecimal():
            wrong.append(f"AGENT_TOKEN_CAP is {token_cap}; write a whole number of tokens")
        for problem in wrong:
            print(f"  - {problem}")
        if wrong:
            return 1
        conn = sf.connect("PLATFORM_ANALYST")
        sf.scalar(conn, "use warehouse PLATFORM_MCP_WH")
        sf.scalar(conn, "alter session set statement_timeout_in_seconds = 30")
    else:
        conn = sf.connect()
    as_of = sf.scalar(conn, f"select max(date_day) from {gold}.agg_kitchen_daily") if args.as_of == "latest" else args.as_of
    if as_of is None:
        print(f"  - {gold}.agg_kitchen_daily is empty, so it has no latest day; build gold first")
        return 1
    if args.agent:
        columns = {name: set(m["columns"]) for name, m in models_.items() if m["schema"] == "gold"}
        return agent_round(cases, columns, conn, gold, as_of, target, int(token_cap))
    results = live_checks(cases, conn, gold, silver, as_of)
    write_results(as_of, {"as_of": str(as_of), "target": target, "areas": names}, results)
    failed = [r for r in results if not r["pass"]]
    for r in failed:
        print(f"  - {r['id']}: gold answers {r['answer']}, silver recomputes {r['check']}")
    print(f"eval live: {len(results) - len(failed)}/{len(results)} cases match an independent recompute from silver on {target} for {as_of}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
