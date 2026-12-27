import argparse
import re
import sys

import yaml
from kb import ROOT, git_files

SQL_DIRECTORIES = ("dbt/models/", "dbt/tests/")
ONE_TO_ONE = "dbt/models/one_to_one/"
ADAPTERS = ("tools/sf.py", "tools/bq.py")
FIXES = {
    "convert_timezone": "a project macro",
    "count_if": "sum(case when ...) or a project macro",
    "countif": "sum(case when ...) or a project macro",
    "date": "the local_date macro for a local day, cast(... as date) otherwise",
    "date_add": "dbt.dateadd or a project macro",
    "date_diff": "dbt.datediff or a project macro",
    "date_sub": "dbt.dateadd or a project macro",
    "dateadd": "dbt.dateadd or a project macro",
    "datediff": "dbt.datediff or a project macro",
    "div0": "dbt_utils.safe_divide or a project macro",
    "format_date": "a project macro",
    "generate_date_array": "dbt_utils.date_spine or a project macro",
    "if": "case when",
    "iff": "case when",
    "parse_date": "cast(... as date) or a project macro",
    "safe_cast": "dbt.safe_cast or a project macro",
    "safe_divide": "dbt_utils.safe_divide or a project macro",
    "sha2": "a project macro",
    "timestamp_add": "dbt.dateadd or a project macro",
    "timestamp_diff": "dbt.datediff or a project macro",
    "timestamp_sub": "dbt.dateadd or a project macro",
    "timestamp_trunc": "dbt.date_trunc or a project macro",
    "unnest": "a project macro",
}
TYPES = {"float64": "float", "int64": "integer"}
FUNCTION = re.compile(rf"(?<![\w.])({'|'.join(FIXES)})\s*\(", re.I)
CAST = re.compile(rf"\bas\s+({'|'.join(TYPES)})\s*\)", re.I)
COMMENT = re.compile(r"""('[^'\n]*'|"[^"\n]*")|--[^\n]*|/\*.*?\*/|\{#.*?#\}""", re.S)
JINJA = re.compile(r"\{\{.*?\}\}|\{%.*?%\}", re.S)
JINJA_IF = re.compile(r"\bif\b")
YAML_WORD = re.compile(r"\b(date|if|now)\s+\(", re.I)
CONFIG = re.compile(r"\{\{-?\s*config\(.*?\)\s*-?\}\}", re.S)
CLOCK = re.compile(r"\b(current_date|current_time|current_datetime|current_timestamp|localtime|localtimestamp|run_started_at|(?:getdate|sysdate|systimestamp|now)(?=\s*\())\b", re.I)
CLIENT = re.compile(r"^\s*(?:import|from)\s+(?:snowflake\b|google\.cloud(?:\.bigquery\b|\s+import\b(?:\s*\([^)]*|.*)\bbigquery\b))", re.M)
SOURCE = re.compile(r"\bsource\s*\(")
REF = re.compile(r"""\bref\s*\(\s*(?:['"]\w+['"]\s*,\s*)?['"](\w+)['"]""")


def problems(paths, root=ROOT):
    found = []
    for path in paths:
        if path.endswith(".py"):
            if path not in ADAPTERS and CLIENT.search((root / path).read_text(encoding="utf-8").replace("\\\n", " ")):
                found.append(f"{path}: R4 imports a warehouse client; move the warehouse calls into tools/sf.py or tools/bq.py")
        elif path.startswith(SQL_DIRECTORIES):
            text = (root / path).read_text(encoding="utf-8")
            code = COMMENT.sub(lambda match: match[1] or "", text)
            code = JINJA.sub(lambda match: JINJA_IF.sub("", match[0]), code)
            if path.endswith(".yml"):
                code = YAML_WORD.sub(r"\1", code)
            if not path.startswith(ONE_TO_ONE):
                for name in sorted({name.lower() for name in FUNCTION.findall(CONFIG.sub("", code))}):
                    found.append(f"{path}: R1 warehouse-only function {name}; use {FIXES[name]}")
                for name in sorted({name.lower() for name in CAST.findall(code)}):
                    found.append(f"{path}: R1 warehouse-only type {name}; use {TYPES[name]}")
            for name in sorted({name.lower() for name in CLOCK.findall(code)}):
                found.append(f"{path}: R5 reads the clock with {name}; take the date from as_of()")
            if (path.endswith(".sql") and path.startswith("dbt/models/") and not path.startswith(ONE_TO_ONE)
                    and not (root / path).name.startswith("stg_") and SOURCE.search(code)):
                found.append(f"{path}: R2 calls source() outside a staging model; read the stg_ model with ref()")
            if path == "dbt/models/gold/_exposures.yml":
                gold = {model.stem for model in (root / "dbt/models/gold").rglob("*.sql")}
                exposures = (yaml.safe_load(text) or {}).get("exposures") or []
                for dependency in sorted({str(dependency) for exposure in exposures for dependency in exposure.get("depends_on") or []}):
                    ref = REF.search(dependency)
                    name = ref.group(1) if ref else dependency
                    if name not in gold:
                        found.append(f"{path}: R3 exposure depends on {name}, which is not a gold model; point it at a gold model")
    return found


def main(argv=None):
    argparse.ArgumentParser(description="Port rules: warehouse SQL, sources, exposures, warehouse clients and the clock.").parse_args(argv)
    tracked = git_files("ls-files", "--cached", "--others", "--exclude-standard")
    paths = [path for path in tracked if (path.endswith(".py") or path.startswith(SQL_DIRECTORIES)) and (ROOT / path).is_file()]
    found = problems(paths)
    for problem in found:
        print(f"  - {problem}")
    print(f"ports: {len(paths)} files checked; {len(found)} problems")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
