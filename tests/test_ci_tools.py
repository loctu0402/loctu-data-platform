import json
import os
import subprocess
from contextlib import nullcontext
from datetime import date

import ci_report
import latest_as_of
import pytest
import sf
import yaml
from ci_report import render
from detect import ROUNDS, dbt_impact, model_reach, new_changelog_entries, plan, unit_of
from kb import CODEOWNERS, MANIFEST, ROOT, codeowners
from lint import lint
from platform_tasks import CHAINS, enabled
from structure import findings


def jobs_of(workflow):
    return yaml.safe_load((ROOT / ".github/workflows" / workflow).read_text(encoding="utf-8"))["jobs"]


def run_bash(script, folder, **environment):
    return subprocess.run(["bash", "-eo", "pipefail", "-c", script], cwd=folder, env={**os.environ, **environment}, capture_output=True, text=True)


def ran(p):
    return [r for r in ROUNDS if p["rounds"][r]]


@pytest.mark.parametrize("path, unit", [
    ("dbt/models/gold/ops/fct_orders.sql", "dbt"),
    ("kb/savings/metrics/balance.md", "kb:savings"),
    ("kb/rules.md", "kb"),
    ("kb/_template/metric.md", "kb"),
    ("evals/golden/kitchen_ops/K01.yaml", "golden:kitchen_ops"),
    ("evals/template_case.yaml", "evals"),
    ("airflow/dags/platform_dates.py", "airflow"),
    ("migration/export_history.py", "migration"),
    (".github/workflows/ci.yml", "ci"),
    ("tools/gate.py", "ci"),
    ("tests/test_daily_report.py", "tests"),
    ("README.md", "docs"),
    ("ingestion/generator.py", "ingestion"),
    ("snowflake/setup/04_grants.sql", "snowflake"),
    ("plugin/kitchen-analytics/.mcp.json", "plugin"),
    (".claude-plugin/marketplace.json", "plugin"),
    ("ops/compose/docker-compose.yml", "ops"),
    ("ops/deploy/apply.sh", "ops"),
    (".dockerignore", "airflow"),
])
def test_every_path_maps_to_one_unit(path, unit):
    assert unit_of(path) == unit


def test_a_kb_change_skips_the_dbt_rounds():
    p = plan(["kb/savings/metrics/balance.md"])
    assert ran(p) == ["test", "gate", "ground", "eval"]
    assert p["kb_areas"] == ["savings"] and p["eval_areas"] == ["savings"] and not p["contracts"]


def test_a_golden_case_change_runs_lint_test_and_eval_for_its_area():
    p = plan(["evals/golden/kitchen_ops/K04.yaml"])
    assert ran(p) == ["lint", "test", "eval"]
    assert p["kb_areas"] == [] and p["eval_areas"] == ["kitchen_ops"]


@pytest.mark.parametrize("path, unit", [
    ("dbt/macros/apply_policies.sql", "dbt"),
    ("kb/rules.md", "kb"),
    ("evals/golden/savings/S01.yaml", "golden:savings"),
    ("evals/template_case.yaml", "evals"),
])
def test_a_change_to_a_file_the_tests_read_runs_the_test_round(path, unit):
    assert plan([path])["rounds"]["test"] == [unit]


def test_a_readme_change_runs_nothing():
    assert ran(plan(["README.md"])) == []


def test_a_migration_change_runs_lint_and_test():
    assert ran(plan(["migration/export_history.py"])) == ["lint", "test"]


def test_a_dbt_change_runs_the_gate_round():
    rounds = plan(["dbt/models/gold/ops/fct_orders.sql"])["rounds"]
    assert rounds["gate"] == rounds["dbt_ci"] == ["dbt"]


def test_an_ops_change_runs_lint_and_test():
    rounds = plan(["ops/deploy/apply.sh"])["rounds"]
    assert rounds["lint"] == rounds["test"] == ["ops"]


def test_an_ingestion_change_runs_the_test_round():
    assert "ingestion" in plan(["ingestion/generator.py"])["rounds"]["test"]


def test_a_snowflake_setup_change_runs_the_test_round_only():
    assert ran(plan(["snowflake/setup/04_grants.sql"])) == ["test"]


def test_a_plugin_change_runs_the_test_round_only():
    assert ran(plan(["plugin/kitchen-analytics/references/glossary.md"])) == ["test"]


@pytest.mark.parametrize("path", ["airflow/dags/platform_dates.py", "ops/compose/docker-compose.yml", ".dockerignore"])
def test_a_change_to_the_image_or_its_stack_runs_lint_test_and_the_image_check(path):
    assert ran(plan([path])) == ["lint", "test", "dag_check"]


@pytest.mark.parametrize("path", ["dbt/models/gold/ops/fct_orders.sql", "kb/rules.md", "ingestion/generator.py", "docs/alerts.md"])
def test_the_image_is_not_built_for_a_model_the_kb_the_loaders_or_a_page(path):
    assert plan([path])["rounds"]["dag_check"] == []


def test_the_workflow_has_a_job_for_every_round_and_the_report_waits_for_it():
    jobs = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))["jobs"]
    assert set(jobs) == {"detect", *ROUNDS, "report"} and set(jobs["report"]["needs"]) == {"detect", *ROUNDS}
    assert set(jobs["detect"]["outputs"]) == {*ROUNDS, "warehouse"} and ROUNDS == ci_report.ROUNDS


def test_a_key_reaches_the_runner_as_a_file_only_when_the_account_is_set(tmp_path):
    steps = yaml.safe_load((ROOT / ".github/actions/setup/action.yml").read_text(encoding="utf-8"))["runs"]["steps"]
    [step] = [step for step in steps if "SNOWFLAKE_PRIVATE_KEY" in step.get("env", {})]
    assert step["if"] == "inputs.snowflake_account != ''" and "${{" not in step["run"]
    result = run_bash(step["run"], tmp_path, RUNNER_TEMP=".", GITHUB_ENV="github_env", SNOWFLAKE_ACCOUNT="account", SNOWFLAKE_PRIVATE_KEY="line one\nline two")
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")
    assert (tmp_path / "snowflake.p8").read_text(encoding="utf-8") == "line one\nline two\n"
    assert (tmp_path / "github_env").read_text(encoding="utf-8").splitlines() == [
        "SNOWFLAKE_ACCOUNT=account", "SNOWFLAKE_USER=PLATFORM_CI_SVC", "SNOWFLAKE_ROLE=PLATFORM_CI", "SNOWFLAKE_WAREHOUSE=PLATFORM_WH",
        "SNOWFLAKE_PRIVATE_KEY_PATH=./snowflake.p8"]


def test_dbt_ci_waits_for_the_gate_and_runs_for_a_pull_request_with_a_warehouse():
    jobs = jobs_of("ci.yml")
    assert jobs["detect"]["outputs"]["warehouse"] == "${{ secrets.SNOWFLAKE_ACCOUNT != '' }}"
    job = jobs["dbt_ci"]
    assert job["needs"] == ["detect", "lint", "gate"]
    for condition in ("!cancelled()", "github.event_name == 'pull_request'", "needs.detect.outputs.dbt_ci == 'true'",
                      "needs.detect.outputs.warehouse == 'true'", "!contains(needs.*.result, 'failure')"):
        assert condition in job["if"]
    assert job["env"] == {"DBT_CI_SCHEMA": "PR_${{ github.event.pull_request.number }}"}


BUILD_ALL = "dbt build --profiles-dir . --target ci --vars {as_of: 2026-12-01}"
BUILD_CHANGED = [
    "dbt clone --select state:modified+,config.materialized:incremental --state prod-state --profiles-dir . --target ci --vars {as_of: 2026-12-01}",
    "dbt build --select state:modified+ --defer --state prod-state --profiles-dir . --target ci --vars {as_of: 2026-12-01}",
]


@pytest.mark.parametrize("status, broken, code, commands", [
    ("200", "none", 0, BUILD_CHANGED),
    ("404", "none", 0, [BUILD_ALL]),
    ("503", "none", 1, []),
    ("200", "clone", 1, BUILD_CHANGED[:1]),
    ("200", "build", 1, BUILD_CHANGED),
    ("200", "python", 1, []),
])
def test_dbt_ci_builds_what_changed_and_everything_without_a_production_manifest(tmp_path, status, broken, code, commands):
    [script] = [step["run"] for step in jobs_of("ci.yml")["dbt_ci"]["steps"] if "dbt build" in step.get("run", "")]
    stand_ins = """
curl() { echo "$STATUS"; }
python() { echo 2026-12-01; test "$BROKEN" != python; }
dbt() { echo "dbt $*" >> ../commands; echo "Done. PASS=1"; test "$BROKEN" != "$1"; }
"""
    (tmp_path / "dbt").mkdir()
    result = run_bash(stand_ins + script, tmp_path, STATUS=status, BROKEN=broken, MANIFEST_URL="https://example.invalid/manifest.json")
    asked = tmp_path / "commands"
    assert (result.returncode, asked.read_text(encoding="utf-8").splitlines() if asked.exists() else []) == (code, commands)
    if status == "503":
        assert "https://example.invalid/manifest.json answered 503" in result.stdout


@pytest.mark.parametrize("found, code, out, err", [
    (date(2026, 12, 1), 0, "2026-12-01\n", ""),
    (None, 1, "", "RAW.AUDIT.LOAD_LOG is empty, so there is no as-of to build for\n"),
])
def test_the_latest_as_of_is_the_last_day_in_the_load_log(monkeypatch, capsys, found, code, out, err):
    asked = []
    monkeypatch.setattr(sf, "connect", lambda: nullcontext("connection"))
    monkeypatch.setattr(sf, "scalar", lambda conn, sql: asked.append(sql) or found)
    assert latest_as_of.main([]) == code
    assert asked == ["select max(as_of) from RAW.AUDIT.LOAD_LOG"] and capsys.readouterr() == (out, err)


def test_an_image_build_leaves_no_artifact_for_the_report_to_download():
    jobs = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))["jobs"]
    builds = [step for job in jobs.values() for step in job["steps"] if step.get("uses", "").startswith("docker/build-push-action")]
    assert builds and all(step.get("env", {}).get("DOCKER_BUILD_RECORD_UPLOAD") is False for step in builds)


def test_the_image_check_expects_the_dags_of_each_environment():
    jobs = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))["jobs"]
    script = "\n".join(step.get("run", "") for step in jobs["dag_check"]["steps"])
    for environment in ("test", "prod"):
        expected = " ".join(sorted(dag for dag in CHAINS if enabled(dag, environment)))
        assert f'check_dags {environment} "{expected}"' in script


def test_the_image_check_lists_the_dags_of_each_environment_from_an_empty_database():
    jobs = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))["jobs"]
    [script] = [step["run"] for step in jobs["dag_check"]["steps"] if "check_dags" in step.get("run", "")]
    each_time = script.split("check_dags() {")[1].split("\n}\n")[0]
    assert script.count("docker run --rm ") == each_time.count("docker run --rm ") == 1
    assert script.count("airflow db migrate") == each_time.count("airflow db migrate") == 1


def test_a_tooling_change_runs_every_round_on_every_area():
    p = plan(["tools/detect.py"])
    assert ran(p) == ROUNDS
    assert p["kb_areas"] == ["kitchen_ops", "market", "savings"] and p["contracts"]


def test_downstream_models_route_to_their_kb_area():
    manifest = {
        "nodes": {
            "model.data_platform.stg_kitchen__orders": {"name": "stg_kitchen__orders", "original_file_path": "models/silver/kitchen/stg_kitchen__orders.sql"},
            "model.data_platform.fct_orders": {"name": "fct_orders", "original_file_path": "models/gold/ops/fct_orders.sql"},
        },
        "sources": {},
        "exposures": {"exposure.data_platform.daily_report": {"name": "daily_report"}},
        "child_map": {"model.data_platform.stg_kitchen__orders": ["model.data_platform.fct_orders"], "model.data_platform.fct_orders": ["exposure.data_platform.daily_report"]},
    }
    assert dbt_impact(["dbt/models/silver/kitchen/stg_kitchen__orders.sql"], manifest) == (["stg_kitchen__orders"], ["fct_orders", "stg_kitchen__orders"], ["daily_report"])
    p = plan(["dbt/models/silver/kitchen/stg_kitchen__orders.sql"], manifest)
    assert ran(p) == ["lint", "test", "structure", "gate", "ground", "eval", "dbt_ci"]
    assert p["kb_areas"] == ["kitchen_ops"] and p["contracts"]
    assert p["model_reach"] == {"dbt/models/silver/kitchen/stg_kitchen__orders.sql": ["fct_orders", "stg_kitchen__orders"]}


def test_model_reach_keeps_model_sql_only_and_falls_back_to_the_file_name():
    paths = ["dbt/models/gold/ops/fct_orders.sql", "dbt/models/gold/ops/_ops__models.yml", "dbt/tests/assert_aum_moves_only_by_flows.sql", "kb/savings/index.md"]
    assert model_reach(paths, None) == {"dbt/models/gold/ops/fct_orders.sql": ["fct_orders"]}
    assert model_reach(paths, {"nodes": {}, "sources": {}, "exposures": {}, "child_map": {}}) == {"dbt/models/gold/ops/fct_orders.sql": ["fct_orders"]}


def test_a_project_file_counts_every_model_as_reached():
    manifest = {"nodes": {}, "sources": {}, "exposures": {}, "child_map": {}}
    p = plan(["dbt/dbt_project.yml"], manifest)
    assert p["dbt"]["all"] and p["kb_areas"] == ["kitchen_ops", "market", "savings"]


@pytest.mark.skipif(not MANIFEST.exists(), reason="run make parse first")
def test_a_source_change_reaches_the_savings_marts_in_the_real_manifest():
    p = plan(["dbt/models/silver/wallet/stg_wallet__transactions.sql"], json.loads(MANIFEST.read_text(encoding="utf-8")))
    assert {"fct_savings_daily", "agg_savings_flow_daily", "dim_account"} <= set(p["dbt"]["reached"])
    assert "fct_orders" not in p["dbt"]["reached"]
    assert p["kb_areas"] == ["savings"] and "daily_report" in p["dbt"]["exposures"]


def test_new_changelog_entries_are_the_headings_a_diff_adds():
    diff = [
        "diff --git a/kb/savings/changelog.md b/kb/savings/changelog.md",
        "--- a/kb/savings/changelog.md",
        "+++ b/kb/savings/changelog.md",
        "@@ -9,0 +10,4 @@",
        "+## Balance counts pending deposits, 3 March 2027",
        "+**Type:** definition-change. **Affects:** [fct_savings_daily](tables/fct_savings_daily.md).",
        "-## An entry the change removed",
        "diff --git a/kb/kitchen_ops/changelog.md b/kb/kitchen_ops/changelog.md",
        "--- a/kb/kitchen_ops/changelog.md",
        "+++ /dev/null",
        "+## A heading with no file to belong to",
    ]
    assert new_changelog_entries(diff) == {"savings": ["Balance counts pending deposits, 3 March 2027"]}


def test_codeowners_uses_only_patterns_detect_understands():
    rules = codeowners(CODEOWNERS)
    assert all(pattern == "*" or (pattern.startswith("/") and pattern.endswith("/")) for pattern, _ in rules)
    assert plan(["kb/savings/index.md"])["owners"] == {"kb:savings": ["@loctu0402"]}


def test_lint_rejects_broken_yaml_and_python(tmp_path):
    (tmp_path / "bad.yml").write_text("a: [1\n", encoding="utf-8")
    (tmp_path / "bad.py").write_text("def broken(:\n", encoding="utf-8")
    problems, counts = lint([str(tmp_path / "bad.yml"), str(tmp_path / "bad.py")])
    assert counts["YAML"] == 1 and counts["Python"] == 1 and len(problems) == 2


@pytest.mark.parametrize("sql", ["select from where", "select 1 from `{gold}.t`"])
def test_lint_parses_golden_sql_as_snowflake(tmp_path, sql):
    case = tmp_path / "evals" / "golden" / "savings" / "S99.yaml"
    case.parent.mkdir(parents=True)
    case.write_text(f"expected_sql: |\n  {sql}\ncheck_sql: |\n  select 1\n", encoding="utf-8")
    problems, _ = lint([case.as_posix()])
    assert len(problems) == 1 and "expected_sql is not valid Snowflake SQL" in problems[0]


@pytest.mark.parametrize("sql, form", [
    ("select safe_divide(1, 2)", "safe_divide("),
    ("select date_trunc(date_day, month) from {gold}.t", "date_trunc("),
    ("select date '{as_of}' - interval 6 day", "interval 6 day"),
])
def test_lint_reports_a_bigquery_form_in_a_golden_case(tmp_path, sql, form):
    case = tmp_path / "evals" / "golden" / "savings" / "S99.yaml"
    case.parent.mkdir(parents=True)
    case.write_text(f"expected_sql: |\n  select date_trunc('month', date '{{as_of}}') - interval '6 day'\ncheck_sql: |\n  {sql}\n", encoding="utf-8")
    problems, _ = lint([case.as_posix()])
    assert problems == [f"{case.as_posix()} check_sql holds BigQuery SQL: {form}"]


def test_lint_reports_a_broken_port_rule(tmp_path):
    (tmp_path / "client.py").write_text("import snowflake.connector\n", encoding="utf-8")
    problems, _ = lint([(tmp_path / "client.py").as_posix()])
    assert len(problems) == 1 and "R4 imports a warehouse client" in problems[0]


def test_report_shows_each_round_why_it_ran_and_what_stopped():
    p = plan(["kb/savings/metrics/balance.md"])
    needs = {"gate": {"result": "failure"}, "ground": {"result": "skipped"}, "eval": {"result": "skipped"}}
    logs = {"gate": "  - kb/savings/metrics/balance.md leaves sections empty: ['Formula']\ngate: KB savings; 1 problems\n"}
    report = render(p, needs, logs)
    assert "| lint | - | skipped | not needed by this change |" in report
    assert "| gate | kb:savings | failed | gate: KB savings; 1 problems |" in report
    assert "| ground | kb:savings | not run | an earlier round failed |" in report
    assert "- gate: kb/savings/metrics/balance.md leaves sections empty" in report
    assert "| kb:savings | @loctu0402 |" in report


def test_report_says_when_the_live_eval_had_no_warehouse():
    p = plan(["evals/golden/savings/S01.yaml"])
    report = render(p, {"lint": {"result": "success"}, "eval": {"result": "success"}}, {"eval": "eval offline: 17 cases; 0 problems\n"})
    assert "| eval live | warehouse secret | skipped | no GCP_SA_KEY secret" in report


@pytest.mark.parametrize("warehouse, row", [
    ("false", "| dbt_ci | dbt | skipped | no SNOWFLAKE_ACCOUNT secret, so no changed model was built on Snowflake |"),
    ("true", "| dbt_ci | dbt | not run | it needs a pull request on which lint and gate did not fail |"),
])
def test_report_says_why_no_changed_model_was_built(warehouse, row):
    needs = {"detect": {"result": "success", "outputs": {"warehouse": warehouse}}, "dbt_ci": {"result": "skipped"}}
    assert row in render(plan(["dbt/models/gold/ops/fct_orders.sql"]), needs, {}).splitlines()


def test_structure_prints_the_rows_behind_a_failed_check_and_the_error_of_a_broken_one():
    nodes = {
        "model.dbt_project_evaluator.fct_root_models": {"name": "fct_root_models", "resource_type": "model", "relation_name": '"structure"."main"."fct_root_models"'},
        "test.dbt_project_evaluator.is_empty_fct_root_models_": {"name": "is_empty_fct_root_models_", "resource_type": "test",
                                                                 "depends_on": {"nodes": ["model.dbt_project_evaluator.fct_root_models"]}},
        "test.dbt_project_evaluator.is_empty_fct_model_fanout_": {"name": "is_empty_fct_model_fanout_", "resource_type": "test", "depends_on": {"nodes": []}},
        "model.dbt_project_evaluator.stg_nodes": {"name": "stg_nodes", "resource_type": "model"},
    }
    results = [
        {"unique_id": "model.dbt_project_evaluator.fct_root_models", "status": "success"},
        {"unique_id": "test.dbt_project_evaluator.is_empty_fct_root_models_", "status": "warn"},
        {"unique_id": "test.dbt_project_evaluator.is_empty_fct_model_fanout_", "status": "pass"},
        {"unique_id": "model.dbt_project_evaluator.stg_nodes", "status": "error", "message": "Parser Error"},
    ]
    asked = []

    def rows_of(relation):
        asked.append(relation)
        return [{"child": "rpt_orphan", "parent": None}]

    assert findings(results, nodes, rows_of) == ["fct_root_models: child=rpt_orphan", "stg_nodes did not run: Parser Error"]
    assert asked == ['"structure"."main"."fct_root_models"']


def test_report_without_a_plan_points_at_detect():
    assert "Detect did not finish" in render(None, {}, {})
