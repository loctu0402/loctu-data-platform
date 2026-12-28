import re
import shutil
import subprocess

import pytest
from conftest import ROOT
from test_ci_tools import run_bash

APPLY = (ROOT / "ops" / "deploy" / "apply.sh").read_text(encoding="utf-8")
AZURE_IDENTITY = "169.254.169.254"


def test_apply_refuses_during_a_run_and_rolls_back_on_failure():
    assert "DEPLOY FAILED: a DAG run is active" in APPLY and "rolled back to" in APPLY and "DEPLOYED" in APPLY
    assert APPLY.index("active_runs.sh") < APPLY.index("docker compose pull")


def test_no_ops_script_forces_or_names_a_place():
    for path in (ROOT / "ops").rglob("*.sh"):
        text = path.read_text(encoding="utf-8").replace(AZURE_IDENTITY, "")
        assert "--force" not in text and "reset --hard origin" not in text, path.name
        assert not re.search(r"\b\d{1,3}(\.\d{1,3}){3}\b", text), path.name


def git(folder, *arguments):
    return subprocess.run(["git", *arguments], cwd=folder, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def origin(tmp_path, monkeypatch):
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_NAME", "someone")
        monkeypatch.setenv(f"GIT_{role}_EMAIL", "someone@example.invalid")
    folder = tmp_path / "origin"
    shutil.copytree(ROOT / "ops", folder / "ops")
    for name in (".gitattributes", ".gitignore"):
        shutil.copy(ROOT / name, folder)
    git(folder, "init", "--initial-branch", "main")
    git(folder, "add", ".")
    git(folder, "commit", "--message", "one")
    git(tmp_path, "clone", "origin", "checkout")
    git(folder, "commit", "--allow-empty", "--message", "two")
    return folder


def write_env(checkout, image):
    (checkout / "ops/compose/.env").write_text(f"AIRFLOW_PORT='8080'\nAIRFLOW_IMAGE='{image}'\nSHADOW='on'\n", encoding="utf-8", newline="\n")


DOCKER = """
docker() {
    asked="$(sed -n "s/^AIRFLOW_IMAGE='\\(.*\\)'$/\\1/p" .env) $*"
    echo "$asked" >> "$ASKED"
    case "$asked" in
        *psql*) printf '%s' "$ACTIVE" ;;
        *latest_as_of*) echo 2026-12-01 ;;
    esac
    case "$asked" in *"$BROKEN"*) return 1 ;; esac
}
export -f docker
"""


def apply(checkout, commit, active="", broken="nothing"):
    asked = checkout.parent / "asked"
    result = run_bash(DOCKER + 'bash ops/deploy/apply.sh "$COMMIT"', checkout, COMMIT=commit, ACTIVE=active, BROKEN=broken,
                      ASKED=asked.as_posix(), IMAGE_REPOSITORY="registry.invalid/platform")
    return result.returncode, result.stdout.splitlines(), asked.read_text(encoding="utf-8").splitlines()


ACTIVE_RUNS = "exec -T postgres psql --username airflow --dbname airflow --tuples-only --no-align --command"
IN_SCHEDULER = "compose exec -T -w /opt/platform airflow-scheduler"


def test_a_deploy_checks_the_new_image_and_builds_with_it(origin, tmp_path):
    checkout, commit = tmp_path / "checkout", git(origin, "rev-parse", "HEAD")
    write_env(checkout, "data-platform:one")
    code, output, [active_runs, *asked] = apply(checkout, commit)
    assert (code, output[-1]) == (0, f"DEPLOYED {commit}")
    assert active_runs.startswith("data-platform:one compose ") and ACTIVE_RUNS in active_runs
    assert asked == [f"registry.invalid/platform:{commit} {command}" for command in (
        "compose pull",
        "compose up -d --wait",
        f"{IN_SCHEDULER} airflow dags reserialize",
        f"{IN_SCHEDULER} airflow dags list-import-errors",
        f"{IN_SCHEDULER} /opt/pipeline/bin/python tools/latest_as_of.py",
        f"{IN_SCHEDULER} bash -c cd dbt && /opt/pipeline/bin/dbt build --target prod --profiles-dir . --vars '{{as_of: 2026-12-01}}'",
        f"{IN_SCHEDULER} /opt/pipeline/bin/python tools/check_semantic.py --as-of 2026-12-01",
        f"{IN_SCHEDULER} /opt/pipeline/bin/python tools/check_access.py --via sql --target prod")]
    assert git(checkout, "rev-parse", "HEAD") == commit
    assert (checkout / "ops/compose/.env").read_text(encoding="utf-8") == (
        f"AIRFLOW_PORT='8080'\nAIRFLOW_IMAGE='registry.invalid/platform:{commit}'\nSHADOW='on'\n")


def test_a_deploy_during_a_run_names_the_run_and_changes_nothing(origin, tmp_path):
    checkout, commit = tmp_path / "checkout", git(origin, "rev-parse", "HEAD")
    write_env(checkout, "data-platform:one")
    before = git(checkout, "rev-parse", "HEAD")
    code, output, asked = apply(checkout, commit, active="platform_daily|scheduled__one|running")
    assert (code, output) == (1, ["platform_daily|scheduled__one|running", "DEPLOY FAILED: a DAG run is active"])
    assert len(asked) == 1 and git(checkout, "rev-parse", "HEAD") == before
    assert "AIRFLOW_IMAGE='data-platform:one'" in (checkout / "ops/compose/.env").read_text(encoding="utf-8")


@pytest.mark.parametrize("step, broken", [
    (4, "platform:{commit} compose up"),
    (5, "dags list-import-errors"),
    (6, "latest_as_of"),
    (6, "check_access"),
])
def test_a_failed_step_brings_back_the_commit_and_the_image_from_before(origin, tmp_path, step, broken):
    checkout, commit = tmp_path / "checkout", git(origin, "rev-parse", "HEAD")
    write_env(checkout, "data-platform:one")
    before = git(checkout, "rev-parse", "HEAD")
    code, output, asked = apply(checkout, commit, broken=broken.format(commit=commit))
    assert (code, output[-1]) == (1, f"DEPLOY FAILED at step {step}; rolled back to {before}")
    assert broken.format(commit=commit) in asked[-2] and asked[-1] == "data-platform:one compose up -d --wait"
    assert git(checkout, "rev-parse", "HEAD") == before
    assert "AIRFLOW_IMAGE='data-platform:one'" in (checkout / "ops/compose/.env").read_text(encoding="utf-8")


def test_a_commit_that_is_not_ahead_of_the_checkout_is_not_deployed(origin, tmp_path):
    checkout = tmp_path / "checkout"
    older = git(checkout, "rev-parse", "HEAD")
    git(checkout, "pull", "--ff-only")
    write_env(checkout, "data-platform:two")
    current = git(checkout, "rev-parse", "HEAD")
    code, output, asked = apply(checkout, older)
    assert (code, output[-1]) == (1, f"DEPLOY FAILED at step 3; rolled back to {current}")
    assert git(checkout, "rev-parse", "HEAD") == current and not any("compose pull" in command for command in asked)


def test_a_rollback_that_fails_says_so(origin, tmp_path):
    checkout, commit = tmp_path / "checkout", git(origin, "rev-parse", "HEAD")
    write_env(checkout, "data-platform:one")
    code, output, _ = apply(checkout, commit, broken="compose up")
    assert (code, output[-1]) == (1, f"DEPLOY FAILED at step 4; the rollback to {git(checkout, 'rev-parse', 'HEAD')} failed too")


def test_the_image_holds_every_file_the_deploy_runs_in_it():
    dockerfile = (ROOT / "airflow" / "Dockerfile").read_text(encoding="utf-8")
    allowed = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
    for folder in ("tools", "kb", "dbt", "snowflake/semantic"):
        assert f"COPY --chown=airflow:root {folder} /opt/platform/{folder}\n" in dockerfile and f"!{folder}" in allowed, folder
