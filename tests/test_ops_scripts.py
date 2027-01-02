import re
import shutil
import subprocess

import pytest
import yaml
from kb import MANIFEST, ROOT
from test_ci_tools import jobs_of, run_bash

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
APPLY_VIEW = "/opt/pipeline/bin/python tools/apply_semantic.py"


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
        f"{IN_SCHEDULER} {APPLY_VIEW}",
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


def test_a_deploy_without_a_running_stack_says_so(origin, tmp_path):
    checkout, commit = tmp_path / "checkout", git(origin, "rev-parse", "HEAD")
    write_env(checkout, "data-platform:one")
    code, output, asked = apply(checkout, commit, broken="psql")
    assert (code, output[-1:]) == (1, ["DEPLOY FAILED: the database of the stack does not answer, so nobody knows whether a DAG run is active"])
    assert len(asked) == 1


def test_a_deploy_without_an_image_to_go_back_to_says_so(origin, tmp_path):
    checkout, commit = tmp_path / "checkout", git(origin, "rev-parse", "HEAD")
    (checkout / "ops/compose/.env").write_text("AIRFLOW_PORT='8080'\n", encoding="utf-8", newline="\n")
    before = git(checkout, "rev-parse", "HEAD")
    code, output, _ = apply(checkout, commit)
    assert (code, output[-1:]) == (1, ["DEPLOY FAILED: ops/compose/.env has no line AIRFLOW_IMAGE, so there is no image to go back to"])
    assert git(checkout, "rev-parse", "HEAD") == before


@pytest.mark.parametrize("step, broken", [
    (4, "platform:{commit} compose up"),
    (5, "dags list-import-errors"),
    (6, "latest_as_of"),
    (6, "platform:{commit} " + f"{IN_SCHEDULER} {APPLY_VIEW}"),
    (6, "check_access"),
])
def test_a_failed_step_brings_back_the_commit_the_image_and_a_changed_view(origin, tmp_path, step, broken):
    checkout, commit = tmp_path / "checkout", git(origin, "rev-parse", "HEAD")
    write_env(checkout, "data-platform:one")
    before = git(checkout, "rev-parse", "HEAD")
    code, output, asked = apply(checkout, commit, broken=broken.format(commit=commit))
    assert (code, output[-1]) == (1, f"DEPLOY FAILED at step {step}; rolled back to {before}")
    [failed] = [place for place, command in enumerate(asked) if broken.format(commit=commit) in command]
    assert asked[failed + 1:] == ["data-platform:one compose up -d --wait"] + [f"data-platform:one {IN_SCHEDULER} {APPLY_VIEW}"] * (step == 6)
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


@pytest.mark.parametrize("step, broken", [(4, "compose up"), (6, APPLY_VIEW)])
def test_a_rollback_that_fails_says_so(origin, tmp_path, step, broken):
    checkout, commit = tmp_path / "checkout", git(origin, "rev-parse", "HEAD")
    write_env(checkout, "data-platform:one")
    code, output, _ = apply(checkout, commit, broken=broken)
    assert (code, output[-1]) == (1, f"DEPLOY FAILED at step {step}; the rollback to {git(checkout, 'rev-parse', 'HEAD')} failed too")


def test_the_test_stack_cannot_point_at_production():
    env = dict(line.split("=", 1) for line in (ROOT / "ops" / "compose" / "test.env.example").read_text(encoding="utf-8").split())
    assert env["DW_DATABASE"] == "ANALYTICS_TEST" and env["RAW_DATABASE"] == "RAW_TEST" and env["PLATFORM_ENV"] == "test"


def test_the_example_of_the_test_stack_names_what_compose_asks_for_and_nothing_unknown():
    compose = (ROOT / "ops" / "compose" / "docker-compose.yml").read_text(encoding="utf-8")
    known = set(re.findall(r"^(\w+)=", (ROOT / "ops" / "compose" / ".env.example").read_text(encoding="utf-8"), re.M))
    names = set(re.findall(r"^(\w+)=", (ROOT / "ops" / "compose" / "test.env.example").read_text(encoding="utf-8"), re.M))
    assert set(re.findall(r"(?<!\$)\$\{(\w+):\?", compose)) - {"AIRFLOW_IMAGE"} <= names <= known


def test_what_run_sh_sets_reaches_the_containers():
    [exported] = re.findall(r"^export (PLATFORM_ENV=.+)$", (ROOT / "ops" / "test" / "run.sh").read_text(encoding="utf-8"), re.M)
    names = [setting.split("=")[0] for setting in exported.split()]
    environment = yaml.safe_load((ROOT / "ops" / "compose" / "docker-compose.yml").read_text(encoding="utf-8"))["x-airflow"]["environment"]
    assert names == ["PLATFORM_ENV", "DW_DATABASE", "RAW_DATABASE", "SHADOW", "REPORT_MODE"]
    assert all(environment.get(name, "").startswith(f"${{{name}:") for name in names)


TEST_DOCKER = """
docker() {
    echo "$AIRFLOW_IMAGE $PLATFORM_ENV $DW_DATABASE $RAW_DATABASE $(printenv SHADOW REPORT_MODE | xargs)" > "$ASKED.env"
    echo "$*" >> "$ASKED"
    case "$*" in
        *latest_as_of*) echo 2026-12-01 ;;
        *platform_dates*) echo 2026-12-02T00:30:00+07:00 ;;
        *"dags state"*) echo "a line of the log"; if [ "$(wc -l < "$ASKED.slept")" -lt 2 ]; then echo running; else echo "$STATE"; fi ;;
    esac
}
sleep() { echo "$1" >> "$ASKED.slept"; }
export -f docker sleep
"""


@pytest.mark.parametrize("state, options, code", [("success", "", 0), ("failed", "", 1), ("success", "--keep", 0)])
def test_a_branch_runs_its_own_image_on_the_test_databases(origin, tmp_path, state, options, code):
    git(origin, "switch", "--create", "change")
    git(origin, "commit", "--allow-empty", "--message", "three")
    checkout, commit, asked = tmp_path / "checkout", git(origin, "rev-parse", "HEAD"), tmp_path / "asked"
    result = run_bash(f"{TEST_DOCKER}bash ops/test/run.sh change {options}", checkout, STATE=state, ASKED=asked.as_posix(),
                      IMAGE_REPOSITORY="registry.invalid/platform", DW_DATABASE="ANALYTICS", RAW_DATABASE="RAW", PLATFORM_ENV="prod", SHADOW="on", REPORT_MODE="send")
    assert (result.returncode, result.stdout.splitlines()[-1]) == (code, f"TEST RUN {state} for 2026-12-01 on {commit}")
    assert git(tmp_path / "checkout-test", "rev-parse", "HEAD") == commit != git(checkout, "rev-parse", "HEAD")
    assert (tmp_path / "asked.env").read_text(encoding="utf-8") == f"registry.invalid/platform:{commit} test ANALYTICS_TEST RAW_TEST off dry-run\n"
    commands = asked.read_text(encoding="utf-8").splitlines()
    assert all(re.match(r"compose -p airflow-test --env-file \S+/checkout/ops/compose/test\.env -f \S+/checkout-test/ops/compose/docker-compose\.yml ", command)
               for command in commands)
    steps = [command.split("docker-compose.yml ")[1].removeprefix("exec -T -w /opt/platform airflow-scheduler ") for command in commands]
    assert steps == [
        "down --volumes",
        "up -d --wait",
        "/opt/pipeline/bin/python tools/latest_as_of.py",
        "/opt/pipeline/bin/python /opt/airflow/dags/platform_dates.py 2026-12-01 2026-12-01",
        "airflow dags reserialize",
        "airflow dags trigger --logical-date 2026-12-02T00:30:00+07:00 platform_daily",
        "airflow dags unpause platform_daily",
        *["airflow dags state platform_daily 2026-12-02T00:30:00+07:00"] * 2,
        *([] if options else ["down --volumes"])]


def script_of(job, text):
    [script] = [step["run"] for step in jobs_of("deploy.yml")[job]["steps"] if text in step.get("run", "")]
    return script


def test_nothing_is_deployed_before_the_settings_are_complete():
    workflow = yaml.safe_load((ROOT / ".github/workflows/deploy.yml").read_text(encoding="utf-8"))
    assert workflow[True] == {"push": {"branches": ["staging", "main"]}} and workflow["permissions"] == {"contents": "read"}
    assert workflow["concurrency"] == {"group": "deploy-${{ github.ref }}", "cancel-in-progress": False}
    jobs = workflow["jobs"]
    assert set(jobs) == {"settings", "staging", "production", "docs"} and "environment" not in jobs["settings"]
    for name, branch in (("staging", "staging"), ("production", "main")):
        assert jobs[name]["needs"] == "settings" and jobs[name]["environment"] == name
        assert jobs[name]["if"] == f"github.ref_name == '{branch}' && needs.settings.outputs.complete == 'true'"
    assert jobs["docs"]["needs"] == "production" and "if" not in jobs["docs"]


SNOWFLAKE = {"SNOWFLAKE_ACCOUNT", "SNOWFLAKE_PRIVATE_KEY"}
MACHINE = {"AZURE_CLIENT_ID", "AZURE_TENANT_ID", "AZURE_SUBSCRIPTION_ID", "VM_RESOURCE_GROUP", "VM_NAME", "PLATFORM_USER", "PLATFORM_CHECKOUT"}


@pytest.mark.parametrize("branch, needed, without", [
    ("main", SNOWFLAKE | MACHINE, SNOWFLAKE | MACHINE),
    ("main", SNOWFLAKE | MACHINE, {"VM_NAME"}),
    ("main", SNOWFLAKE | MACHINE, set()),
    ("staging", SNOWFLAKE | {"STAGING_HASH_SALT"}, {"STAGING_HASH_SALT"}),
    ("staging", SNOWFLAKE | {"STAGING_HASH_SALT"}, set()),
])
def test_the_summary_names_each_setting_that_is_missing(tmp_path, branch, needed, without):
    [step] = jobs_of("deploy.yml")["settings"]["steps"]
    assert step["env"] == {name: f"${{{{ secrets.{name} != '' }}}}" for name in SNOWFLAKE | MACHINE | {"STAGING_HASH_SALT"}}
    present = {name: "true" if name in needed - without else "false" for name in step["env"]}
    result = run_bash(step["run"], tmp_path, GITHUB_REF_NAME=branch, GITHUB_OUTPUT="output", GITHUB_STEP_SUMMARY="summary", **present)
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "output").read_text(encoding="utf-8") == f"complete={'false' if without else 'true'}\n"
    if without:
        [line] = (tmp_path / "summary").read_text(encoding="utf-8").splitlines()
        assert line.startswith(f"Nothing was deployed from {branch}") and set(line.split(": ")[1].split()) == without
    else:
        assert not (tmp_path / "summary").exists()


def test_the_public_log_masks_the_names_of_the_cloud_and_the_machine():
    text = (ROOT / ".github/workflows/deploy.yml").read_text(encoding="utf-8")
    assert "vars." not in text and all(f"${{{{ secrets.{name} }}}}" in text for name in MACHINE)


NO_RESULT = "DEPLOY FAILED: the machine gave no result; look for ops/deploy/logs/abc.log on it"
RUN_ON_THE_MACHINE = """
az() {
    printf '%s\\n' "${@:1:9}" "${@:12}" > "$ASKED"
    echo "Enable succeeded: "
    ( eval "${11}" ) 2>&1 || true
}
sudo() { echo "sudo ${*:1:3}" >> "$ASKED"; "${@:4}"; }
"""


@pytest.mark.parametrize("last_line, printed, code", [
    ("DEPLOYED abc", "DEPLOYED abc", 0),
    ("DEPLOYED abcdef", "DEPLOYED abcdef", 1),
    ("DEPLOY FAILED at step 6; rolled back to one", "DEPLOY FAILED at step 6; rolled back to one", 1),
    ("bash: a line that says nothing about the deploy", NO_RESULT, 1),
])
def test_the_job_log_holds_the_result_and_the_machine_keeps_the_rest(tmp_path, last_line, printed, code):
    folder = tmp_path / "checkout/ops/deploy"
    folder.mkdir(parents=True)
    (folder / "apply.sh").write_text('echo "$IMAGE_REPOSITORY $1"\necho "could not reach account.example.invalid" >&2\n'
                                     f'echo "{last_line}"\n', encoding="utf-8", newline="\n")
    asked = tmp_path / "asked"
    result = run_bash(RUN_ON_THE_MACHINE + script_of("production", "az vm"), tmp_path, ASKED=asked.as_posix(), GITHUB_SHA="abc", IMAGE_REPOSITORY="registry.invalid/platform",
                      VM_RESOURCE_GROUP="group", VM_NAME="machine", PLATFORM_USER="platform", PLATFORM_CHECKOUT="checkout")
    assert (result.returncode, result.stdout, result.stderr) == (code, f"{printed}\n", "")
    assert (folder / "logs/abc.log").read_text(encoding="utf-8").splitlines() == [
        "registry.invalid/platform abc", "could not reach account.example.invalid", last_line]
    assert asked.read_text(encoding="utf-8").splitlines() == [
        "vm", "run-command", "invoke", "--resource-group", "group", "--name", "machine", "--command-id", "RunShellScript",
        "--query", "value[].message", "--output", "tsv", "sudo -H -u platform"]


def test_a_refusal_of_the_cloud_shows_no_message_of_the_cloud(tmp_path):
    refused = 'az() { echo "the group named group was not found" >&2; return 1; }\n'
    result = run_bash(refused + script_of("production", "az vm"), tmp_path, GITHUB_SHA="abc", IMAGE_REPOSITORY="registry.invalid/platform",
                      VM_RESOURCE_GROUP="group", VM_NAME="machine", PLATFORM_USER="platform", PLATFORM_CHECKOUT="checkout")
    assert (result.returncode, result.stdout, result.stderr) == (1, "DEPLOY FAILED: Azure did not run the command on the machine\n", "")


def test_git_ignores_the_log_of_a_deploy():
    assert git(ROOT, "check-ignore", "ops/deploy/logs/abc.log") == "ops/deploy/logs/abc.log"


@pytest.mark.parametrize("found, code, output", [(0, 0, ""), (1, 1, "DEPLOY FAILED: no image for abc\n")])
def test_a_commit_without_an_image_is_not_sent_to_the_machine(tmp_path, found, code, output):
    stand_in = 'docker() { echo "$*" > asked; return "$FOUND"; }\n'
    result = run_bash(stand_in + script_of("production", "imagetools"), tmp_path, FOUND=str(found), GITHUB_SHA="abc", IMAGE_REPOSITORY="registry.invalid/platform")
    assert (result.returncode, result.stdout) == (code, output)
    assert (tmp_path / "asked").read_text(encoding="utf-8") == "buildx imagetools inspect registry.invalid/platform:abc\n"
    production = jobs_of("deploy.yml")["production"]
    assert "imagetools" in production["steps"][0]["run"] and production["permissions"] == {"id-token": "write"}
    [pushed] = [step["env"]["IMAGE"] for step in jobs_of("ci.yml")["image"]["steps"] if "IMAGE" in step.get("env", {})]
    assert pushed.split(":$")[0] == production["env"]["IMAGE_REPOSITORY"]


@pytest.mark.parametrize("broken, code, commands", [
    ("nothing", 0, ["dbt build", "check_access"]), ("dbt", 1, ["dbt build"]), ("latest", 1, [])])
def test_a_push_to_staging_builds_every_model_and_checks_the_access(tmp_path, broken, code, commands):
    stand_ins = """
python() { case "$*" in *latest*) echo 2026-12-01; test "$BROKEN" != latest ;; *) echo "python $*" >> "$ASKED" ;; esac; }
dbt() { echo "dbt $*" >> "$ASKED"; test "$BROKEN" != dbt; }
"""
    (tmp_path / "dbt").mkdir()
    asked = tmp_path / "asked"
    result = run_bash(stand_ins + script_of("staging", "dbt build"), tmp_path, BROKEN=broken, ASKED=asked.as_posix())
    everything = {"dbt build": "dbt build --profiles-dir . --target staging --vars {as_of: 2026-12-01}",
                  "check_access": "python tools/check_access.py --via sql --target staging"}
    assert result.returncode == code
    assert (asked.read_text(encoding="utf-8").splitlines() if asked.exists() else []) == [everything[command] for command in commands]


def test_the_docs_publish_the_production_manifest_where_ci_downloads_it():
    [url] = [step["env"]["MANIFEST_URL"] for step in jobs_of("ci.yml")["dbt_ci"]["steps"] if "MANIFEST_URL" in step.get("env", {})]
    published = url.split("github.io/${{ github.event.repository.name }}/")[1]
    [folder] = [step["with"]["path"] for step in jobs_of("deploy.yml")["docs"]["steps"] if step.get("uses", "").startswith("actions/upload-pages-artifact")]
    assert ROOT / folder / published == MANIFEST
    assert "dbt docs generate --profiles-dir . --target prod " in script_of("docs", "dbt docs generate")


def test_the_published_docs_show_a_stand_in_for_the_salt():
    [salt] = [step["env"]["DBT_HASH_SALT"] for step in jobs_of("deploy.yml")["docs"]["steps"] if "DBT_HASH_SALT" in step.get("env", {})]
    assert salt == "not-the-salt-of-production"
    assert re.findall(r"DBT_HASH_SALT: (.+)", (ROOT / ".github/workflows/deploy.yml").read_text(encoding="utf-8")) == ["${{ secrets.STAGING_HASH_SALT }}", salt]


def test_the_image_holds_every_file_the_deploy_runs_in_it():
    dockerfile = (ROOT / "airflow" / "Dockerfile").read_text(encoding="utf-8")
    allowed = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
    for folder in ("tools", "kb", "dbt", "snowflake/semantic", "supabase/migrations"):
        assert f"COPY --chown=airflow:root {folder} /opt/platform/{folder}\n" in dockerfile and f"!{folder}" in allowed, folder
