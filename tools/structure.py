import json
import subprocess
import sys

import duckdb
from kb import ROOT

DBT = ROOT / "dbt"
OUT = DBT / "target" / "structure"
BUILD = ["-m", "dbt.cli.main", "build", "--select", "package:dbt_project_evaluator", "dbt_project_evaluator_exceptions",
         "--profiles-dir", ".", "--target", "structure", "--target-path", "target/structure"]


def findings(results, nodes, rows_of):
    problems = []
    for r in results:
        node = nodes[r["unique_id"]]
        if r["status"] == "error":
            problems.append(f"{node['name']} did not run: {r.get('message')}")
        elif node["resource_type"] == "test" and r["status"] != "pass":
            model = nodes[node["depends_on"]["nodes"][0]]
            for row in rows_of(model["relation_name"]):
                problems.append(f"{model['name']}: " + ", ".join(f"{k}={v}" for k, v in row.items() if v is not None))
    return problems


def main():
    results_file = OUT / "run_results.json"
    results_file.unlink(missing_ok=True)
    run = subprocess.run([sys.executable, *BUILD], cwd=DBT, capture_output=True, text=True)
    if not results_file.exists():
        print(run.stdout + run.stderr)
        print("structure: dbt stopped before any check ran; 1 problems")
        return 1
    results = json.loads(results_file.read_text(encoding="utf-8"))["results"]
    manifest = json.loads((OUT / "manifest.json").read_text(encoding="utf-8"))
    nodes = manifest["nodes"]
    con = duckdb.connect(str(DBT / "target" / "structure.duckdb"), read_only=True)

    def rows_of(relation):
        cursor = con.execute(f"select * from {relation}")
        columns = [d[0] for d in cursor.description]
        return [dict(zip(columns, row)) for row in cursor.fetchall()]

    problems = findings(results, nodes, rows_of)
    for p in problems:
        print(f"  - {p}")
    checks = sum(1 for r in results if nodes[r["unique_id"]]["resource_type"] == "test")
    project = manifest["metadata"]["project_name"]
    models = sum(1 for n in nodes.values() if n["resource_type"] == "model" and n["package_name"] == project)
    print(f"structure: {checks} dbt_project_evaluator checks on {models} models, {len(manifest['sources'])} sources "
          f"and {len(manifest['exposures'])} exposures; {len(problems)} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
