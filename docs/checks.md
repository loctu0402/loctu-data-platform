# Checks catalog: every CI and CD rule, its code line and a real failure

This file lists every rule a CI or CD round of this repo applies: the condition with its code line, an edit that
breaks it, and the message the tool prints. When a round fails, search this file for the message it printed.

A change that adds, changes or removes a check updates this file in the same pull request.

- **State described:** branch `main`, read on 2026-12-28, after the legacy pipeline left the repo. Line numbers
  are of that branch.
- **How the failures were produced:** a scratch clone of commit `11ce9d1` on 2026-12-24, except where a later commit or date is named, one deliberate edit per rule, then the same
  command CI runs. The page holds 8 routing plans, 4 baselines that exit 0 and 82 labelled failures: L1 to L9, T1 to T21, G1 to G29, R1 to R8 and E1 to E15. Output
  blocks are pasted by a script from the recorded results, so they are the tool's own words. A long line is cut
  with `[...]`. The routing plans of section 2.4 and the failures L3, L4, L6, E15, T3, T10 and T11 were run again on 2026-12-28, and L7, L8, G26, G27, G28, T12, T13, T14 and T15 were first run that day. L9 was first run on 2026-12-29, the second edit of T13 and five more on 2026-12-30, and the plan of the README was run again that day. T16 was first run on 2027-01-02. R8 and G29 were first run on 2026-12-31, and G26, G27, G28 and the plans of a silver model, a CI tool and the dbt project file were run again that day.
- **What comes from GitHub:** CI run `51605000629` (pull request 2), read once after it finished.

Sections: 1 the GitHub Actions frame, 2 detect, 3 lint, 4 test, 5 gate, 6 ground, 7 eval, 9 report,
11 checks added later and what they wait for, 12 gaps, 13 structure, 14 dag_check, 15 dbt_ci, image and pr_cleanup, 16 the deploy and the test stack. Numbers 8 and 10 were the deploy rounds, which left with the
legacy pipeline. The other numbers did not move.

## 1. The frame: what GitHub Actions lets a repo set, and what this repo sets

### 1.1 The words

| Word | What it is | Here |
|---|---|---|
| Workflow | One YAML file under `.github/workflows/`. GitHub runs it when its trigger fires. | `ci.yml` (name `ci`), `pr_cleanup.yml` (section 15.3) and `deploy.yml` (section 16) |
| Trigger (`on:`) | The event that starts a run. | `ci.yml:3-8` |
| Job | A list of steps on one fresh machine. Jobs run in parallel unless `needs` orders them. | 11 jobs in `ci`, 1 in `pr_cleanup`, 4 in `deploy` |
| Runner (`runs-on:`) | The machine. A GitHub-hosted runner is created for the job and thrown away after it. | `ubuntu-latest` everywhere |
| Step | `uses:` calls a packaged action, `run:` runs shell. A step that exits non-zero fails the job. | Every check tool ends with `return 1 if problems else 0` |
| Action | A reusable step someone published, pinned by version. | `actions/checkout@v4`, `actions/setup-python@v5`, `actions/upload-artifact@v4`, `actions/download-artifact@v4`, `docker/setup-buildx-action@v4`, `docker/build-push-action@v7`, and in the deploy `azure/login@v3`, `actions/upload-pages-artifact@v5`, `actions/deploy-pages@v5` |
| Composite action | A local action that bundles steps so jobs do not repeat them. | `.github/actions/setup/action.yml`: Python 3.12, pip cache, `pip install -r requirements.txt`, then `dbt deps` for the two dbt packages. When a job hands it the Snowflake account, it also writes the private key to a file |
| `needs:` | The jobs that must finish first. It also gives access to their result and outputs. | `gate` needs `detect, lint`; `report` needs the other ten |
| `if:` | A condition on a job or a step. False means skipped, which is not a failure. | `ci.yml:56`, `:115`, `:292`, `:310` |
| Job output | A small string one job hands to later jobs. | `detect` hands ten `true` or `false` values, `ci.yml:27-37`: one per round, whether a Snowflake account is set, and whether the image is published |
| Artifact | Files a job uploads. Later jobs download them, and so can a person from the run page. | `plan` (the routing plan), `result-<round>` (each round's log), and `image` for one day while the image is published |
| Service container | A Docker container GitHub starts beside the job and stops after it. | `postgres:16` beside the `test` job, `ci.yml:78-85` |
| Secret, variable | Values stored in the repo settings. A secret is masked in logs, a variable is not. | `secrets.SNOWFLAKE_ACCOUNT`, `secrets.SNOWFLAKE_PRIVATE_KEY`, `vars.PUBLISH_IMAGE`, and for the deploy the ones listed in `docs/architecture.md`, section Deploy. The repo holds none of them today. |
| `env:` | Environment variables, at workflow, job or step level. | `ci.yml:21-22`, `:86-87`, `:45-47` |
| `permissions:` | What the run's own token may do. | Read-only by default, `ci.yml:10-11`. Only `report` may write a pull request comment, `ci.yml:294-296`, and only `image` may write to the registry, `ci.yml:275-276`. |
| `concurrency:` | Runs that share a group name do not overlap. | `ci.yml:13-15` |
| `environment:` | A named deploy target that can require a reviewer before the job starts. | `staging`, `production` and `github-pages` in `deploy.yml`. The repo has 0 environments, and no job that names one runs before the settings are complete. |
| Step summary | A file a step appends Markdown to. GitHub shows it on the run page. | `ci.yml:309` |

Cost: the repo is public and uses only standard GitHub-hosted runners, which GitHub does not bill for public
repositories. A larger runner or a private repo would be billed.

### 1.2 Triggers

```yaml
# .github/workflows/ci.yml:3-8
on:
  pull_request:
    branches: [staging, main]
  push:
    branches: [main]
  workflow_dispatch:
```

| Trigger | When | What `detect` compares |
|---|---|---|
| `pull_request` | A pull request is opened, reopened or gets a new commit, into `staging` or `main`. | The base commit against the head commit of the pull request |
| `push` to `main` | A merge lands on `main`. | The commit before the push against the new one |
| `workflow_dispatch` | Someone presses Run workflow, or runs `gh workflow run ci`. | Nothing to compare, so every tracked file counts as changed |

The two commits reach `detect` through `ci.yml:46-47`. An empty or all-zero base means "every file":
`tools/detect.py:187-188`. A renamed file counts under its old path and its new one (`:190`), so a file that moves out of a folder still
starts the rounds of that folder.

```yaml
# .github/workflows/ci.yml:44-48
- id: plan
  env:
    BASE: ${{ github.event.pull_request.base.sha || github.event.before }}
    HEAD: ${{ github.event.pull_request.head.sha || github.sha }}
  run: python tools/detect.py --base "$BASE" --head "$HEAD" --ref "$GITHUB_REF" --out plan.json --github-output
```

### 1.3 The job graph

```text
detect --+--> lint ------> gate ------> ground ------> eval ---+
         +--> test ------------------------------------------- +--> report (always runs)
         +--> structure -------------------------------------- +
         +--> dag_check -------------------------------------- +
gate ------> dbt_ci ------------------------------------------ +
every round except dbt_ci -> image --------------------------- +
```

`structure` joined the graph on 2026-12-26 and is section 13. `dag_check` joined it on 2026-12-28 and is section 14.
`dbt_ci` and `image` joined it on 2026-12-29 and are section 15.

`gate`, `ground` and `eval` are a chain on purpose: a knowledge base that breaks its own template is not compared
with dbt, and one that disagrees with dbt is not evaluated. `test` does not wait for the chain.

Real durations, run `51605000629`: detect 56 s, lint 54 s, test 90 s, simulate 42 s, gate 42 s, ground 46 s,
eval 40 s, report 12 s. The whole run took 5 minutes 22 seconds.

With `structure`, run `51950904432`: detect 50 s, lint 44 s, test 84 s, structure 51 s, simulate 56 s, gate 57 s,
ground 46 s, eval 64 s, report 6 s. The whole run took 5 minutes 2 seconds, because `structure` runs beside `lint`.
The nine jobs used 458 seconds of runner time between them. Both runs are from before the `simulate` job was removed.

### 1.4 What decides whether a job runs

Three things, in this order.

1. **The plan.** `detect` writes `lint=true` or `lint=false` and so on. Each round starts only on `true`:

```yaml
# .github/workflows/ci.yml:54-57
lint:
  needs: detect
  if: needs.detect.outputs.lint == 'true'
  runs-on: ubuntu-latest
```

2. **`needs`.** GitHub skips a job when a job it needs failed or was skipped, unless the job's `if` says otherwise.
3. **The override.** A change to one KB file needs `gate` but not `lint`. Without an override, the skipped `lint`
   would skip `gate` too. `!cancelled()` removes that default, and the last clause still stops the chain after a
   real failure:

```yaml
# .github/workflows/ci.yml:113-115
gate:
  needs: [detect, lint]
  if: ${{ !cancelled() && needs.detect.outputs.gate == 'true' && !contains(needs.*.result, 'failure') }}
```

`report` uses `if: ${{ always() }}` so it runs whatever happened, then fails itself when any round failed or was
cancelled (`ci.yml:315-316`). That makes `report` the one check whose colour stands for the whole run.

### 1.5 How a failing tool fails the job

Each round runs `python tools/<round>.py ... | tee results/<round>.log`. A pipe normally returns the exit code of
its last command, which is `tee`, and `tee` always succeeds. The failure survives because of this setting:

```yaml
# .github/workflows/ci.yml:17-19
defaults:
  run:
    shell: bash
```

With `shell: bash` written out, GitHub runs each step as `bash --noprofile --norc -e -o pipefail`. The run log of
the lint job prints that line. On the laptop:

```text
$ bash -c 'false | tee /dev/null; echo "without pipefail the pipe exits $?"'
without pipefail the pipe exits 0
$ bash -o pipefail -c 'false | tee /dev/null; echo "with pipefail the pipe exits $?"'
with pipefail the pipe exits 1
```

Without lines 17 to 19 GitHub falls back to `bash -e` with no `pipefail`, and every round would pass whatever its
tool printed. GitHub's workflow syntax page lists both forms under `jobs.<job_id>.steps[*].shell`.

### 1.6 How jobs share data

Every job starts on an empty machine, so each one checks the repo out and installs Python again, and nothing a
job wrote is there for the next job. Two channels exist.

| Channel | Carries | Written | Read |
|---|---|---|---|
| Job output | Ten booleans | `tools/detect.py:197-199` appends `lint=true` lines to the file named by `$GITHUB_OUTPUT`. The last two are expressions, `ci.yml:36-37` | `needs.detect.outputs.lint` in each job's `if` |
| Artifact `plan` | `plan.json`: files, units, rounds, KB areas, owners, and the changelog headings a pull request adds | `ci.yml:49-52` | Each round downloads it and passes `--plan plan.json` |
| Artifact `result-<round>` | The round's log | `ci.yml:68-72`, also when the round failed (`if: !cancelled()`) | `report` downloads all of them into `ci/`, `ci.yml:302-306` |
| Artifact `image` | The image `dag_check` loaded the DAGs from, `ci.yml:261-269` | after the checks, only while the image is published | `image` alone. The pattern of `report` leaves it out |

### 1.7 Concurrency

```yaml
# .github/workflows/ci.yml:13-15
concurrency:
  group: ci-${{ github.event_name == 'push' && github.sha || github.ref }}
  cancel-in-progress: ${{ github.event_name == 'pull_request' }}
```

A second push to a pull request cancels the run still going for the first, because only the newest commit matters.
A push to `main` has a group of its own, named after the commit, so a later push neither cancels it nor takes its place in the queue. Turning off
`cancel-in-progress` alone would not do: a group keeps one waiting run, and a newer one replaces it. Two pushes to `main` can therefore run at the same time.
`pr_cleanup.yml` takes the group of its pull request too, so a run that still builds is stopped before its schemas are dropped.

### 1.8 Secrets and the optional work

```yaml
# .github/workflows/ci.yml:36-37
warehouse: ${{ secrets.SNOWFLAKE_ACCOUNT != '' }}
publish_image: ${{ vars.PUBLISH_IMAGE == 'true' && (github.event_name != 'pull_request' || github.event.pull_request.head.repo.full_name == github.repository) }}
```

GitHub does not allow `secrets.*` inside an `if`. `detect` turns "is the secret set" into an output, and the job `dbt_ci` and the live step of
`eval` test that output (`ci.yml:174`, `:164`). With no secret both are skipped and the report says so. A pull request from a fork never receives
secrets, so it gets the same skip. `pr_cleanup.yml` has no `detect`, so it tests an environment value of its job and writes its line to the summary of its own run.

A job that needs Snowflake passes the two secrets to the setup action. The action writes the key to `$RUNNER_TEMP/snowflake.p8`, readable by the
runner's user alone, and sets the variables the clients read: the user `PLATFORM_CI_SVC`, the role `PLATFORM_CI` and the path of the file. The key is on no command line.
A pull request from a branch of this repo runs its own code with that key, so whoever can push a branch can do what `PLATFORM_CI` can: read `RAW` and `ANALYTICS`, and write the CI and the staging database.

### 1.9 What GitHub offers that this repo does not use

| Feature | What it does | Why it is not here |
|---|---|---|
| `paths:` filter on a trigger | Starts the workflow only when certain files change. | A workflow that does not start reports nothing, so a required check would wait forever. Routing is done inside `detect`, and `report` always answers. |
| `schedule:` | Runs on a cron. | Nothing in CI is time-based. Scheduled work belongs to Airflow. |
| `strategy.matrix` | Runs one job over several versions. | One Python, one dbt version. |
| `timeout-minutes` | Stops a stuck job. | Not set, so GitHub's limit of 6 hours applies. Listed in section 12. |
| Branch protection | A repo setting that blocks a merge until named checks pass and a review is given. | On for `main` since 2026-12-24: check `report` required, a pull request required with 0 approvals, admins included, no force push and no delete. No review is required yet. |
| Reusable workflow (`workflow_call`) | One workflow calls another. | One short workflow, one composite action is enough. |

## 2. detect: which rounds does this change need?

- **Command:** `python tools/detect.py --base <sha> --head <sha> --ref <ref> --out plan.json --github-output` (`ci.yml:48`).
  By hand: `python tools/detect.py --files <path> ...`
- **Code:** `tools/detect.py`, 204 lines.
- **It judges no change.** Its job is the plan, and it exits 0 whatever the change holds. A git error, such as a base commit that is not in
  the clone, raises in `tools/kb.py:132`: then the job `detect` fails, no round runs and `report` fails with it.

### 2.1 Step one: each changed file gets a unit

```python
# tools/detect.py:26-55
PATHS = [
    ("dbt/", "dbt"),
    ("kb/", "kb"),
    ("evals/", "evals"),
    ("airflow/", "airflow"),
    (".dockerignore", "airflow"),
    ("ops/", "ops"),
    ("report/", "report"),
    ("ingestion/", "ingestion"),
    ("supabase/", "ingestion"),
    ("migration/", "migration"),
    ("snowflake/", "snowflake"),
    ("plugin/", "plugin"),
    (".claude-plugin/", "plugin"),
    ("tests/", "tests"),
    ("tools/", "ci"),
    (".github/", "ci"),
    ("Makefile", "ci"),
    ("requirements.txt", "ci"),
    (".sqlfluff", "ci"),
]


def unit_of(path):
    parts = path.split("/")
    if parts[0] == "kb" and len(parts) > 2 and not parts[1].startswith("_"):
        return f"kb:{parts[1]}"
    if parts[:2] == ["evals", "golden"] and len(parts) > 3:
        return f"golden:{parts[2]}"
    return next((unit for prefix, unit in PATHS if path == prefix or (prefix.endswith("/") and path.startswith(prefix))), "docs")
```

The first matching prefix wins. A KB file takes its area: `kb/savings/metrics/balance.md` is `kb:savings`. A file under no prefix
is `docs`.

### 2.2 Step two: each unit asks for rounds

```python
# tools/detect.py:9-25
ROUNDS = ["lint", "test", "structure", "gate", "ground", "eval", "dbt_ci", "dag_check"]
UNIT_ROUNDS = {
    "dbt": {"lint", "test", "structure", "gate", "dbt_ci"},
    "kb": {"test", "gate"},
    "golden": {"lint", "test", "gate"},
    "evals": {"lint", "test"},
    "airflow": {"lint", "test", "dag_check"},
    "ops": {"lint", "test", "dag_check"},
    "report": {"lint", "test"},
    "ingestion": {"lint", "test"},
    "migration": {"lint", "test"},
    "snowflake": {"test"},
    "plugin": {"test"},
    "tests": {"test"},
    "ci": set(ROUNDS),
    "docs": {"lint", "test"},
}
```

`docs` is every page: `docs/`, `README.md`, `CLAUDE.md` and `.claude/`. The tests read some of them, such as `docs/erd.md`, `docs/alerts.md` and the skill
`answer-from-kb`, so a change to a page runs the tests that hold it and the task number rule of lint. The price is two jobs on a pull request that changes
only pages. In run `52377392173` on `main` the job `lint` took 41 seconds and the job `test` 89 seconds. The option rejected was to wait for the next code
change, which would then fail on a page it did not touch.

A golden case runs `gate` because `kb/manifest.yml` names the cases of each metric and table (rule G29).

`gate`, `ground` and `eval` are then widened by area (`tools/detect.py:123-129`): any unit that puts a KB area in
scope runs all three for that area.

### 2.3 Step three: a dbt change is followed downstream

`dbt_impact` (`tools/detect.py:58-81`) finds the manifest nodes whose file changed, then walks `child_map` to
every model and exposure they feed. A reached gold model that has a table atom pulls its KB area into gate, ground
and eval. A dbt file that is no model's file, such as `dbt_project.yml`, returns `None`, and so does a missing
manifest: then every model counts as reached (`tools/detect.py:111-113`). `ci.yml:43` lets `detect` go on when
`dbt parse` fails for exactly that reason.

### 2.4 Real plans

One KB metric file. No SQL changed, so lint skips. The test round runs, because the tests read the KB:

```text
$ python tools/detect.py --files kb/savings/metrics/balance.md
1 changed files in 1 units: kb:savings
  kb:savings           kb/savings/metrics/balance.md
KB areas for gate and ground: savings. Golden areas for eval: savings.
  lint      skips
  test      runs   kb:savings
  structure skips
  gate      runs   kb:savings
  ground    runs   kb:savings
  eval      runs   kb:savings
  dbt_ci    skips
  dag_check skips
  approve  kb:savings           @loctu0402
exit code 0
```

One silver model. The walk reaches four gold models, one of them in another area, and the two exposures that read them:

```text
$ python tools/detect.py --files dbt/models/silver/wallet/stg_wallet__transactions.sql
1 changed files in 1 units: dbt
  dbt                  dbt/models/silver/wallet/stg_wallet__transactions.sql
dbt: changed stg_wallet__transactions; reaches agg_load_health_daily, agg_savings_flow_daily, dim_account, fct_savings_daily, int_wallet__account_day, stg_wallet__transactions; exposures daily_report, semantic_view_load_health
KB areas for gate and ground: data_health, savings. Golden areas for eval: data_health, savings.
  lint      runs   dbt
  test      runs   dbt
  structure runs   dbt
  gate      runs   dbt
  ground    runs   dbt
  eval      runs   dbt
  dbt_ci    runs   dbt
  dag_check skips
  approve  dbt                  @loctu0402
exit code 0
```

The Postgres sink and its test:

```text
$ python tools/detect.py --files ingestion/sources.py tests/test_sources_postgres.py
2 changed files in 2 units: ingestion, tests
  ingestion            ingestion/sources.py
  tests                tests/test_sources_postgres.py
KB areas for gate and ground: none. Golden areas for eval: none.
  lint      runs   ingestion
  test      runs   ingestion, tests
  structure skips
  gate      skips
  ground    skips
  eval      skips
  dbt_ci    skips
  dag_check skips
  approve  ingestion            @loctu0402
  approve  tests                @loctu0402
exit code 0
```

The history export:

```text
$ python tools/detect.py --files migration/export_history.py
1 changed files in 1 units: migration
  migration            migration/export_history.py
KB areas for gate and ground: none. Golden areas for eval: none.
  lint      runs   migration
  test      runs   migration
  structure skips
  gate      skips
  ground    skips
  eval      skips
  dbt_ci    skips
  dag_check skips
  approve  migration            @loctu0402
exit code 0
```

The README:

```text
$ python tools/detect.py --files README.md
1 changed files in 1 units: docs
  docs                 README.md
KB areas for gate and ground: none. Golden areas for eval: none.
  lint      runs   docs
  test      runs   docs
  structure skips
  gate      skips
  ground    skips
  eval      skips
  dbt_ci    skips
  dag_check skips
  approve  docs                 @loctu0402
exit code 0
```

One CI tool. A tool can break any round, so every round runs on every file:

```text
$ python tools/detect.py --files tools/gate.py
1 changed files in 1 units: ci
  ci                   tools/gate.py
KB areas for gate and ground: data_health, kitchen_ops, market, savings. Golden areas for eval: data_health, kitchen_ops, market, savings.
  lint      runs   ci
  test      runs   ci
  structure runs   ci
  gate      runs   ci
  ground    runs   ci
  eval      runs   ci
  dbt_ci    runs   ci
  dag_check runs   ci
  approve  ci                   @loctu0402
exit code 0
```

The dbt project file:

```text
$ python tools/detect.py --files dbt/dbt_project.yml
1 changed files in 1 units: dbt
  dbt                  dbt/dbt_project.yml
dbt: a project-wide file changed or dbt did not parse, so every model counts as reached
KB areas for gate and ground: data_health, kitchen_ops, market, savings. Golden areas for eval: data_health, kitchen_ops, market, savings.
  lint      runs   dbt
  test      runs   dbt
  structure runs   dbt
  gate      runs   dbt
  ground    runs   dbt
  eval      runs   dbt
  dbt_ci    runs   dbt
  dag_check skips
  approve  dbt                  @loctu0402
exit code 0
```

### 2.5 What detect does not prove

- A wrong routing table skips a round silently. The tables are pinned by the routing tests in `tests/test_ci_tools.py`
  (section 4).
- A new top-level folder is `docs` until it gets a line in `PATHS`, and `docs` runs lint and test only. The line for `ops/`
  covers every later folder under it, so a file such as `ops/deploy/apply.sh` runs lint, test and the image check:

```text
$ python tools/detect.py --files ops/deploy/apply.sh
1 changed files in 1 units: ops
  ops                  ops/deploy/apply.sh
KB areas for gate and ground: none. Golden areas for eval: none.
  lint      runs   ops
  test      runs   ops
  structure skips
  gate      skips
  ground    skips
  eval      skips
  dbt_ci    skips
  dag_check runs   ops
  approve  ops                  @loctu0402
exit code 0
```

## 3. lint: does every changed file parse?

- **Runs for units:** dbt, golden, evals, airflow, ops, report, ingestion, migration, docs, ci.
- **Command:** `python tools/lint.py --plan plan.json` (`ci.yml:64`). By hand: `python tools/lint.py <file>`, or no
  argument for every tracked and new file.
- **Code:** `tools/lint.py`, 104 lines. Config: `.sqlfluff`.
- **Baseline today:**

```text
$ python tools/lint.py
lint: 217 files (49 SQL, 95 Python, 4 shell, 69 YAML); 0 problems
exit code 0
```

The root dialect is Snowflake since 2026-12-28, and every model in the repo is Snowflake SQL.

Files are grouped by extension and each group has one tool:

```python
# tools/lint.py:54-59
groups = {
    "SQL": [p for p in files if p.endswith(".sql") and p.startswith(SQL_DIRS)],
    "Python": [p for p in files if p.endswith(".py")],
    "shell": [p for p in files if p.endswith(".sh")],
    "YAML": [p for p in files if p.endswith((".yml", ".yaml"))],
}
```

### 3.1 SQL: sqlfluff with the project's config

Only SQL under `dbt/models/` and `dbt/tests/` (`tools/lint.py:14`). The tool calls `sqlfluff lint --format json`
and prints each violation as `file:line CODE description` (`tools/lint.py:22-31`). When sqlfluff
crashes or leaves a file out, that is a problem too: `sqlfluff returned 0 of 1 SQL files:` and the end of what it wrote to the error
stream (`:31-32`). Without that line a config it cannot read would pass as no finding. The config:

```ini
# .sqlfluff:1-31
[sqlfluff]
dialect = snowflake
templater = jinja
max_line_length = 140
exclude_rules = ST06, AM04
disable_noqa = True
large_file_skip_byte_limit = 0

[sqlfluff:templater:jinja]
apply_dbt_builtins = True
load_macros_from_path = dbt/macros
library_path = tools/sqlfluff_library

[sqlfluff:templater:jinja:context]
report_timezone = Asia/Ho_Chi_Minh
on_time_minutes = 35

[sqlfluff:templater:jinja:macros]
env_var = {% macro env_var(name, default) %}{{ default }}{% endmacro %}

[sqlfluff:rules:capitalisation.keywords]
capitalisation_policy = lower

[sqlfluff:rules:capitalisation.functions]
extended_capitalisation_policy = lower

[sqlfluff:rules:references.keywords]
ignore_words = accounts

[sqlfluff:rules:structure.subquery]
forbid_subquery_in = both
```

The Jinja templater renders `{{ ref() }}` and the project's macros before the SQL is parsed, which is why the two
project variables are given a value in lines 14 to 16. The templater does not know dbt's `env_var()`, which `hash_key` calls, so
line 19 defines one that returns the default. It does not know the macros of the `dbt` namespace either. Line 12 points to a folder
whose `dbt.py` gives the four the models call, `dateadd`, `datediff`, `date_trunc` and `last_day`, as Snowflake text. Without it a
model that calls one fails with `Undefined jinja template variable: 'dbt'`. A model that calls a fifth needs it added there. In
lint every `var()` renders as the word `item`, so a model writes `'-' ~ var('lookback_days')` and not `-var('lookback_days')`.
`accounts` is allowed as a column name, because `agg_savings_flow_daily` has that column.

Three settings close a way around the rules. `disable_noqa` makes a `-- noqa` comment hide nothing. `large_file_skip_byte_limit = 0` lints
a file of any size, where sqlfluff skips one over 20,000 bytes by default. `forbid_subquery_in = both` lets rule ST05 report a subquery in
`from` as well as in `join`, because a model is written with named CTEs. A SQL file cannot change the config for itself either: lint
reports a line `-- sqlfluff:` in any SQL file (`tools/lint.py:16`, `:82-83`) as `<file>:<line> sets sqlfluff from inside the file; change .sqlfluff`.

**L1. Keywords are lower case** (sqlfluff rule CP01, `.sqlfluff:21-22`). Break it: in
`dbt/models/gold/savings/fct_savings_daily.sql`, write `SELECT` for `select`.

```text
$ python tools/lint.py dbt/models/gold/savings/fct_savings_daily.sql
- dbt/models/gold/savings/fct_savings_daily.sql:4 CP01 Keywords must be lower case.
lint: 1 files (1 SQL, 0 Python, 0 shell, 0 YAML); 1 problems
exit code 1
```

**L2. The SQL must parse** (sqlfluff code PRS). Break it: same file, drop the comma after
`sum(end_balance) as aum_end`.

```text
$ python tools/lint.py dbt/models/gold/savings/fct_savings_daily.sql
- dbt/models/gold/savings/fct_savings_daily.sql:7 LT02 Expected indent of 4 spaces.
- dbt/models/gold/savings/fct_savings_daily.sql:7 PRS Line 7, Position 9: Found unparsable section: 'sum(cash_in_amount) as cash_in_amount,\n        sum(cash_out_amount) as cash_out_...'. Expected: Nothing here. Found <WordSegment: ([L:  7, P:  9]) ' [...]
lint: 1 files (1 SQL, 0 Python, 0 shell, 0 YAML); 2 problems
exit code 1
```

### 3.2 Python: the file compiles

```python
# tools/lint.py:61-65
for p in groups["Python"]:
    try:
        compile((ROOT / p).read_text(encoding="utf-8"), p, "exec")
    except SyntaxError as e:
        problems.append(f"{p}:{e.lineno} {e.msg}")
```

**L3.** Break it: append `def broken(:` to `tools/ci_report.py`.

```text
$ python tools/lint.py tools/ci_report.py
- tools/ci_report.py:74 invalid syntax
lint: 1 files (0 SQL, 1 Python, 0 shell, 0 YAML); 1 problems
exit code 1
```

### 3.3 Shell: `bash -n`

```python
# tools/lint.py:66-69
for p in groups["shell"]:
    result = subprocess.run(["bash", "-n", p], cwd=ROOT, capture_output=True, text=True)
    if result.returncode:
        problems.append(" ".join(result.stderr.split()))
```

`bash -n` reads the script without running it. The repo tracks four shell scripts, all under `ops/`. **L4.** Break it: add a file `tools/probe.sh` that holds `if [ -f x ]; then` and no `fi`.

```text
$ python tools/lint.py tools/probe.sh
- tools/probe.sh: line 2: syntax error: unexpected end of file from `if' command on line 1
lint: 1 files (0 SQL, 0 Python, 1 shell, 0 YAML); 1 problems
exit code 1
```

The lint job then runs `shellcheck` on every tracked script under `ops/`, whatever the change touched (`ci.yml:65-67`):

```yaml
# .github/workflows/ci.yml:65-67
- name: shellcheck reads the scripts under ops
  if: ${{ !cancelled() }}
  run: git ls-files -z 'ops/*.sh' | xargs -0 -r shellcheck -f gcc | sed 's/^/  - /' | tee -a results/lint.log
```

`shellcheck` comes with GitHub's Ubuntu image. Each finding is one line with the file, the line and the rule number, and the report lists it under Problems. The step also runs when `tools/lint.py` has failed, so one push shows the findings of both.
Break it: add an unused `day=1` to a script under `ops/`. The message is then of the form `ops/<file>.sh:3:1: warning: day appears unused. Verify use (or export if used externally). [SC2034]`.
It has not run yet, because the laptop has no `shellcheck`; a test runs the step with a stand-in for it. There is no `make` target.

### 3.4 YAML: the file loads

```python
# tools/lint.py:70-77
for p in groups["YAML"]:
    try:
        docs = list(yaml.safe_load_all((ROOT / p).read_text(encoding="utf-8")))
    except yaml.YAMLError as e:
        problems.append(f"{p}: {' '.join(str(e).split())}")
        continue
    if "evals/golden/" in p:
        problems += golden_sql_problems(p, docs[0] if docs else None)
```

**L5.** Break it: in `evals/golden/savings/S01.yaml`, write `id: [S01`.

```text
$ python tools/lint.py evals/golden/savings/S01.yaml
- evals/golden/savings/S01.yaml: while parsing a flow sequence in "<unicode string>", line 1, column 5: id: [S01 ^ expected ',' or ']', but got ':' in "<unicode string>", line 2, column 5: area: savings ^
lint: 1 files (0 SQL, 0 Python, 0 shell, 1 YAML); 1 problems
exit code 1
```

### 3.5 Golden cases: the two queries are Snowflake SQL

A golden case is YAML, so sqlfluff's file linter never sees its SQL. The tool fills the `{gold}`, `{silver}`
and `{as_of}` placeholders and parses both queries:

```python
# tools/lint.py:37-49
def golden_sql_problems(path, case):
    problems = []
    for key in ("expected_sql", "check_sql"):
        if isinstance(case, dict) and case.get(key):
            try:
                sqlfluff.parse(case[key].format(gold="gold", silver="silver", as_of="2026-12-01"), dialect="snowflake")
            except (APIParsingError, KeyError, ValueError) as e:
                problems.append(f"{path} {key} is not valid Snowflake SQL: {' '.join(str(e).split())[:200]}")
                continue
            forms = sorted(set(BIGQUERY.findall(case[key])))
            if forms:
                problems.append(f"{path} {key} holds BigQuery SQL: {', '.join(forms)}")
    return problems
```

**L6.** Break it: in `S01.yaml`, replace `select aum_end` with `select from where`.

```text
$ python tools/lint.py evals/golden/savings/S01.yaml
- evals/golden/savings/S01.yaml expected_sql is not valid Snowflake SQL: Found 2 issues while parsing string. Line 1, Position 1: Found unparsable section: 'select'. Expected: <Delimited: [<Ref: 'SelectClauseElementSegment'>]> after <WordSegment: ([L: [...]
lint: 1 files (0 SQL, 0 Python, 0 shell, 1 YAML); 1 problems
exit code 1
```

**L8.** A query left in BigQuery form fails to parse when a table stands in backticks. A BigQuery function such as `safe_divide(`
parses as any other name, so a query that parses is also searched for `BIGQUERY` (`tools/kb.py:18-24`): `safe_divide(`, `countif(`,
`date_sub(`, `date_add(`, `if(`, `date_trunc(` with the date first, `interval 6 day` without quotes, and an `@` parameter. The gate
searches the knowledge base with the same pattern (G26). Break it: in `S01.yaml`, write the filter of `expected_sql` as
`date_sub(date_trunc(date '{as_of}', month), interval 1 day)`.

```text
$ python tools/lint.py evals/golden/savings/S01.yaml
- evals/golden/savings/S01.yaml expected_sql holds BigQuery SQL: date_sub(, date_trunc(, interval 1 day
lint: 1 files (0 SQL, 0 Python, 0 shell, 1 YAML); 1 problems
exit code 1
```

### 3.6 Port rules: warehouse code stays behind the adapters

Lint hands the same files to `tools/ports.py` (`tools/lint.py:60`). The five rules are in section 4.5. **L7.** Break it: add a file
`tools/probe.py` that holds `import snowflake.connector`.

```text
$ python tools/lint.py tools/probe.py
- tools/probe.py: R4 imports a warehouse client; move the warehouse calls into tools/sf.py or tools/bq.py
lint: 1 files (0 SQL, 1 Python, 0 shell, 0 YAML); 1 problems
exit code 1
```

### 3.7 Task numbers: a public file names the thing, not the step that built it

```python
# tools/lint.py:78-81
for p in files:
    for number, line in enumerate((ROOT / p).read_text(encoding="utf-8", errors="ignore").split("\n"), 1):
        if TASK_NUMBER.search(line):
            problems.append(f"{p}:{number} holds a task number; name the thing itself")
```

A reader of this repo has no list of numbered tasks, so such a number tells them nothing. The pattern (`tools/lint.py:15`) finds the word with a
capital letter before a number, and `task-` before a digit. It reads every file handed to lint, Markdown included, so the rule covers more files than
the last line counts. "A task 20 seconds after" passes. **L9.** Break it: name a step by its number in line 2 of a new file `docs/probe.md`.

```text
$ python tools/lint.py docs/probe.md
- docs/probe.md:2 holds a task number; name the thing itself
lint: 0 files (0 SQL, 0 Python, 0 shell, 0 YAML); 1 problems
exit code 1
```

A pull request that changes only `kb/`, `snowflake/`, `plugin/` or `tests/` runs no lint round. The next change to `tools/`, `.github/` or the Makefile lints every file and finds the number then.

### 3.8 What lint does not prove

- That a query runs, or that a table or column exists. Nothing connects to a warehouse.
- That Python is correct beyond syntax. An undefined name or a missing import passes.
- SQL outside the two dbt folders. `dbt/macros` and `supabase/migrations/*.sql` are not linted. The second is Postgres
  SQL and the dialect is Snowflake.
- Shell outside `ops/` beyond its syntax. `shellcheck` does not read the `run:` blocks of the workflows either.
- 12 of the 77 loaded sqlfluff rules cannot fire on this repo: 7 belong to other dialects and return at once under
  `snowflake` (OR01, PG01, PG02, TQ01 to TQ04), 3 are off unless forced on (AL07, CV13, RF07) and 2 need configuration
  (AL06, CV09). That leaves 65. Read from the rule classes of sqlfluff 4.5.0 on
  2026-12-26; the Vietnamese guide lists all 79, one line each, with a run of one messy query that trips twelve.
- That the SQL of a KB page parses. The gate only looks for BigQuery forms in it (G26). The 34 blocks were parsed once by hand as Snowflake SQL on 2026-12-28.

## 4. test: does the Python do what it promises?

- **Runs for units:** dbt, kb, `kb:<area>`, `golden:<area>`, evals, airflow, ops, report, ingestion, migration, snowflake, plugin, tests, docs, ci. The tests read files of the first five, for example the masking line of `apply_policies.sql` and the expected statements of the golden cases.
- **Command:** `pytest -q` (`ci.yml:92`), after `make parse` (`ci.yml:91`).
- **Code:** `tests/`, 50 test files and `conftest.py`. No pytest config file exists.
- **Result on commit `e21ce25`:** CI `87 passed in 8.94s`, run `51897239951`. Laptop: 76 passed, 11 skipped, because
  the laptop has no Postgres. The changelog rule of section 5.6 added three tests: the laptop then prints `79 passed, 11 skipped`. Its lineage version and the structure round of section 13 added three more: `82 passed, 11 skipped` on the laptop, and `93 passed in 10.20s` in CI run `51950904432` on commit `bce6f9f`. The landing contract and the fetchers added 14 tests that need no service: `96 passed, 11 skipped` on the laptop. The legacy loader and the as-of rule added 11 tests, four of them on Postgres: `103 passed, 15 skipped` on the laptop. The legacy DAG and its dates added 15 tests that need neither a service nor Airflow: `118 passed, 15 skipped` on the laptop. The final review of the sources branch added a test for the report's as-of and one for the loader's read-only connection, and dropped a DAG test that repeated another: `119 passed, 15 skipped` on the laptop. The engine modules, the Snowflake setup scripts, the port rules checker, the raw loader and the history load added five test files that need no service: `191 passed, 15 skipped` on the laptop for branch `seam`. The legacy loader and DAG tests left with the legacy pipeline and two tests came in: `182 passed, 11 skipped` on the laptop on 2026-12-28. The parity configuration added five tests: `187 passed, 11 skipped` on the laptop the same day. The two migration tools added 20 tests: `207 passed, 11 skipped`. The one-to-one models added four: `211 passed, 11 skipped`. The salt of `hash_key` added six: `217 passed, 11 skipped`. The market area added one: `218 passed, 11 skipped`. The move of the golden cases and the port rules added 27: `245 passed, 11 skipped`. The follow-up checks on golden cases and port rules added 12: `257 passed, 11 skipped`. The agent stage of the eval added 29: `286 passed, 11 skipped`. Its gate, its cap and the comparison rule added 78: `364 passed, 11 skipped`. The sources of a statement and the clock functions added 22: `386 passed, 11 skipped`. The access policies, their checks and the semantic view added 88: `474 passed, 11 skipped`. The analyst plugin and its glossary added 51: `525 passed, 11 skipped`. The test round of a dbt, KB or golden case change added four: `529 passed, 11 skipped`. The forms the reply gate now refuses added 13: `542 passed, 11 skipped`. The refusal of `dev` and the stop on a missing privilege added nine: `551 passed, 11 skipped`. The oil and gold feeds added five: `556 passed, 11 skipped`. The report with its send ledger, the exposures, the serving rows and the dashboard spec added 18: `574 passed, 11 skipped`. Their review added five: `579 passed, 11 skipped`. The nightly chain added eight: `587 passed, 11 skipped`. The text of the alerts added seven: `594 passed, 11 skipped`. What each step waits for replaced one test with three: `596 passed, 11 skipped`. The list of tasks a failure stops added two: `598 passed, 11 skipped`. The run timeout added one: `599 passed, 11 skipped`. The escaping for Slack added one: `600 passed, 11 skipped`. The Fivetran step added eight: `608 passed, 11 skipped`. The schema notice added seven: `615 passed, 11 skipped`. The unit `ops` and the round `dag_check` added nine: `624 passed, 11 skipped`. The Compose file and the job for each round added four: `628 passed, 11 skipped`. A failed sync and the limit on the wait added three: `631 passed, 11 skipped`. The night with both a new and a missing column added one: `632 passed, 11 skipped`. The temporary name of a snapshot, `--refetch` for the sheet, the blank header cell and the tab without a data row added four: `636 passed, 11 skipped`. The build record that is not uploaded added one: `637 passed, 11 skipped`. The five other DAGs, the maintenance tools and the clone added 20: `657 passed, 11 skipped`. The time limits, the name of the dump and the empty database of the image check added four: `661 passed, 11 skipped`. The time limit of the ping added one: `662 passed, 11 skipped`. The flag that keeps the policies out of source freshness added one: `663 passed, 11 skipped`. The steps named on the alert page added one: `664 passed, 11 skipped`. The build on Snowflake, the published image, the cleanup and the items of earlier reviews added 49: `713 passed, 11 skipped`. The image for every push to `main` added seven: `720 passed, 11 skipped`. The deploy and the test stack brought it to `763 passed, 11 skipped`. The data model page, the answer rule, the list of silent failures and the task number rule added 16: `779 passed, 11 skipped`. The rounds of a page change added two: `781 passed, 11 skipped`. The replies of the driver skill and the weekly report added two: `783 passed, 11 skipped`. The keys between gold tables, the report left in dry-run and the age of the ops sheet added 13: `796 passed, 11 skipped`. The fixes after that brought it to `830 passed, 11 skipped`. The comparison by day, its float rule and the lock on the as-of added 21: `851 passed, 11 skipped`. The semantic check without its half a percent added one: `852 passed, 11 skipped`. The load health of each day and source, with its view and its rule, added 28: `880 passed, 11 skipped`. The manifest of the knowledge base added 17: `897 passed, 11 skipped`. The migrations of the source database added 18, three of them on Postgres: `912 passed, 14 skipped`. The check of the source database against its migrations added 15, nine of them on Postgres, and replaced one: `918 passed, 22 skipped`. The quoted code and the index of the operations pages added two: `920 passed, 22 skipped`. Earlier: `87 passed` on `be7d9e2` before the phone prefix changed, `79 passed` on `26ebd45`, `73 passed` on `11ce9d1`.

### 4.1 The Postgres beside the job

```yaml
# .github/workflows/ci.yml:78-87
services:
  postgres:
    image: postgres:16
    env:
      POSTGRES_PASSWORD: postgres
    ports:
      - 5432:5432
    options: --health-cmd pg_isready --health-interval 10s --health-timeout 5s --health-retries 5
env:
  PLATFORM_TEST_PG_DSN: postgresql://postgres:postgres@localhost:5432/postgres
```

GitHub starts `postgres:16`, waits until `pg_isready` answers, and maps its port to the runner. The password is the
throwaway password of a container that lives for one job, so it sits in the file and is not a secret. The tests
reach the database through this fixture:

```python
# tests/conftest.py:85-108
def apply_migrations(conn):
    for path in MIGRATIONS:
        conn.execute(path.read_text(encoding="utf-8"))


@pytest.fixture
def empty_pg():
    dsn = os.environ.get("PLATFORM_TEST_PG_DSN")
    if not dsn:
        pytest.skip("PLATFORM_TEST_PG_DSN is unset")
    assert dsn != os.environ.get("PLATFORM_PG_DSN"), "the pg tests drop schemas, so they never run on the source database"
    conn = connect(dsn)
    conn.execute("drop schema if exists kitchen, story cascade")
    if not conn.execute("select 1 from pg_roles where rolname = 'anon'").fetchone():
        conn.execute("create role anon")
    yield conn
    conn.rollback()
    conn.close()


@pytest.fixture
def pg(empty_pg):
    apply_migrations(empty_pg)
    return empty_pg
```

Line 94 is why the laptop skips. Line 95 is a guard: these tests drop two schemas, so they refuse to run when the
test address equals the real source address. `empty_pg` is a database without tables, and `pg` has the tables of `supabase/migrations/`, applied in file-name order.
The policy migration grants to the role `anon`, which Supabase has and a plain Postgres lacks, so the fixture creates it.

Most generator tests use a short story so they run in seconds:

```python
# tests/conftest.py:18-20
SHORT = Story(seed=7, history_start=date(2026, 11, 25), horizon_end=date(2026, 12, 12),
              rate_cut=date(2026, 12, 5), campaign=(date(2026, 12, 3), date(2026, 12, 7)), fleet_switch=date(2026, 12, 6),
              kitchen_open_offsets=(-300, -200, -60, 0, 5), holidays=(date(2026, 12, 3),))
```

### 4.2 The 953 tests

`tests/test_generator.py`, 17 tests on `ingestion/generator.py` and `ingestion/story.py`:

| Test | Asserts |
|---|---|
| `test_story_file_holds_the_committed_dates` | `story.yml` loads as seed 7, 2026-06-01 to 2027-02-28, rate cut 2026-10-20, campaign 9 to 15 November 2026, fleet switch 2026-10-05, kitchen offsets -300, -200, -60, 0, 50 |
| `test_world_is_deterministic` | Two builds from the same story, with the cache bypassed, give equal frames for every table |
| `test_generator_never_reads_the_clock` | The source text of `generator.py` holds neither `today(` nor `now(` |
| `test_rates_change_on_the_rate_cut_day` | Rate is 0.045 the day before the cut and 0.038 on it, and the rate table spans the whole story |
| `test_campaign_days_sign_up_through_the_campaign` | Every account opened on a campaign day has channel `campaign` |
| `test_fleet_carries_orders_from_the_switch_day` | Deliveries are all `fleet` from the switch day and all `third_party` before it |
| `test_the_story_holidays_are_the_ones_the_market_feed_gives` | The holidays of `story.yml` are the days the holiday feed gives inside the story, so `dim_date` marks the days the generator lifts |
| `test_each_kitchen_has_its_own_demand_level` | Over the days all five kitchens are open, orders rank K01 to K05, and K01 takes more than 1.7 times the orders of K05 |
| `test_each_kitchen_leads_with_a_different_brand` | K01 to K04 each sell most of a different brand, and K05 leads with the brand of K01 |
| `test_orders_grow_over_the_story` | K01 to K04 take over 5 percent more orders in the last week of the short story than in its first week |
| `test_a_holiday_lifts_orders` | On the holiday of the short story, a Thursday, K01 to K04 take over 1.3 times the orders of the Thursday before |
| `test_orders_carry_a_fake_phone_that_repeats` | Every phone matches `00` plus 8 digits, a prefix no subscriber number has, and at least one phone appears twice |
| `test_window_holds_only_its_days` | The window after 1 December up to 2 December holds orders of local day 2 December only |
| `test_consecutive_windows_rebuild_the_state` | Two windows laid end to end equal the single window over both, for every table |
| `test_a_row_before_seven_local_belongs_to_its_local_day` | An event before 07:00 local has the previous UTC date and still falls in the window of its local day |
| `test_aggregator_b_deliveries_arrive_the_next_day` | Completed `aggregator_b` orders have no delivery row in their own day's window and have one in the next day's. Other platforms have theirs the same day |
| `test_targets_cover_each_open_kitchen_platform_and_month` | Target columns are fixed, one row per month, kitchen and platform, December has 15 rows, targets are positive and revenue targets are multiples of 1000, November lists K01 to K03 only |

`tests/test_sources_postgres.py`, 4 tests on `ingestion/sources.py`, all through the `pg` fixture:

| Test | Asserts |
|---|---|
| `test_upsert_writes_new_rows_then_nothing_on_rerun` | 50 orders: the first upsert returns 50, the same frame again returns 0 |
| `test_upsert_counts_only_changed_rows` | After the status of one row changes, the upsert returns 1 |
| `test_every_table_round_trips_unchanged` | Each kitchen table written then read back equals the frame that was written, types included |
| `test_frontier_starts_empty_and_round_trips` | The as-of frontier is `None` on a new schema, and reads back the date that was written |

`tests/test_source_migrations.py`, 14 tests on `supabase/migrations/`. One needs Postgres, the others read the files as text:

| Test | Asserts |
|---|---|
| `test_the_migrations_build_an_empty_database_and_a_second_run_changes_nothing` | On Postgres the folder applies in file-name order to an empty database, and a second run raises nothing and leaves the same tables, columns and types |
| `test_every_file_is_a_migration_with_a_timestamp_of_its_own` | Each name is 14 digits, an underscore, a name and `.sql`, and no two files share a timestamp |
| `test_no_migration_breaks_a_reader_of_the_source` | No file drops or renames a table or a column or changes a column type. The message names the file and says why |
| `test_a_statement_that_breaks_a_reader_is_refused`, 7 cases | Three ways to drop, two to rename and two to change a type are each refused, in capitals and over two lines too |
| `test_a_statement_that_keeps_every_reader_working_is_accepted`, 4 cases | A new column named `type`, a dropped `not null`, a replaced policy and a comment that names a drop are each accepted |

`tests/test_source_schema.py`, 14 tests on `tools/source_schema.py`, which compares the source database with the structure the migration files give. Nine need Postgres, and five use stand-ins:

| Test | Asserts |
|---|---|
| `test_a_fact_is_missing_extra_or_different` | The exact sentence for a fact that only the files have, one that only the database has and a type that differs, and equal facts give no line |
| `test_the_migrations_give_each_column_its_type_and_each_table_its_protection` | The files read as text give `numeric(18,2)` and `timestamp with time zone` as Postgres names them, a type without its constraints, row level security on the three kitchen tables and the one policy |
| `test_a_column_that_a_later_migration_adds_has_its_type` | Two columns of one `alter table` are read with their types, and `not null default true` is no part of the type |
| `test_a_database_that_matches_passes_and_is_read_on_a_read_only_connection` | The code is 0, the connection was set read-only, and the one printed line counts the facts and 0 differences |
| `test_a_difference_fails_the_step_and_is_printed` | Row level security that is off in the database returns 1 and prints its line |
| `test_the_structure_read_from_the_migrations_is_the_one_postgres_creates` | On Postgres the facts read from the files are exactly those of a database built from them: each column with its type, row level security and the policies. It holds no count, so a migration that adds a column needs no edit here |
| `test_a_change_made_by_hand_is_one_difference`, 6 cases | On Postgres a dropped column, an added column, a changed type, row level security switched off, a new policy and a new table each give exactly one line |
| `test_a_table_made_by_hand_survives_the_migrations_and_is_found` | On Postgres a table `kitchen.kitchens` made by hand with other columns stays as it is when the migrations run, and the check lists its two missing columns and its extra one |
| `test_the_connection_of_the_check_refuses_a_write` | On Postgres a `create schema` on the connection the tool opened raises `ReadOnlySqlTransaction` |

`tests/test_operations_pages.py`, 2 tests on the pages of `docs/operations/`:

| Test | Asserts |
|---|---|
| `test_every_line_of_code_a_page_quotes_is_in_the_file_it_names` | A code block that starts with a comment naming a file, such as `# ingestion/sources.py`, holds only lines that are in that file, and the three quotes of the Google Cloud page are found |
| `test_every_page_is_in_the_index` | Each page of the folder has a row in the table of pages of its `README.md` |

`tests/test_dim_date.py`, 3 tests on `dim_date.sql`, which the first two render and run on DuckDB:

| Test | Asserts |
|---|---|
| `test_the_unit_tests_of_the_model_hold_in_duckdb`, 2 cases | The rows of each dbt unit test of the model go in and the expected rows come out: a week starts on its Monday, a quarter on its first day, days 1 to 3 are paydays, and a holiday marks its own day only |
| `test_the_paydays_are_the_days_the_wallet_story_uses` | The model and the generator name the same days of the month, 1, 2, 3, 15 and 16 |

`tests/test_ops_targets_as_typed.py`, 3 tests on `as_typed` of `ingestion/sources.py` and on `stg_ops__monthly_targets.sql`, which they render with the `dedupe` macro and run on DuckDB:

| Test | Asserts |
|---|---|
| `test_the_tab_holds_each_fault_a_hand_typed_sheet_has` | The written tab holds a date as day, month, year, two spellings of a platform, numbers with separators, a number as an exponent, one blank row and one row entered twice |
| `test_staging_reads_the_typed_tab_back_as_the_targets_it_was_typed_from` | The staging model gives back every clean target: same keys, same orders, same net revenue, no extra row |
| `test_a_cell_that_holds_no_number_or_date_is_left_empty` | `n/a` as a number and `December` as a date become null and the row stays |

`tests/test_sources_files.py`, 7 tests on `ingestion/sources.py`. None needs a service: files go to
pytest's `tmp_path` folder and the sheet is the `FakeSheet` class in `conftest.py`:

| Test | Asserts |
|---|---|
| `test_each_file_table_writes_one_partition_per_visible_day` | The window after 1 December up to 3 December writes exactly two event folders, `day=2026-12-02` and `day=2026-12-03` |
| `test_unchanged_partitions_are_not_rewritten` | The first `write_files` writes more than 0 partitions, and the same frames again write 0 |
| `test_every_file_table_reads_back_equal` | Each of the four file tables read back equals the frame that was written, types included, sorted by key |
| `test_a_table_with_no_partition_is_named_with_its_folder` | `read_files` on an empty folder raises `FileNotFoundError` with `no app.events partition under` |
| `test_rating_averages_the_28_days_before_each_sunday` | Three hand-made deliveries of kitchen K01 on the edges of the window, on 2 November, 29 November and 1 November, each at 00:30 local time. As-of Monday 30 November gives week 2026-11-23 with 2 rated deliveries and average 4.5 |
| `test_rating_on_the_story_stays_in_range_and_ends_before_the_as_of` | On the short story with as-of Wednesday 9 December: every average is between 1 and 5, every `week_start` is a Monday, and the last one is 2026-11-30 |
| `test_a_tab_is_written_once` | The first `write_tab` returns True, the second returns False with one write counted, and the sheet holds the header of the targets and one row per target |

`tests/test_generate.py`, 9 tests on `ingestion/generate.py`. Eight go through the `pg` fixture, the
last one needs no service:

| Test | Asserts |
|---|---|
| `test_first_run_bootstraps_the_history` | With no frontier, as-of 1 December writes every order of the state, rewrites the targets tab and leaves the frontier at 2026-12-01 |
| `test_rerun_of_the_same_as_of_changes_nothing` | The same as-of again changes 0 rows in every table, writes 0 partitions and leaves both tabs unchanged |
| `test_an_older_as_of_than_the_frontier_is_refused` | After a run for 2 December, a run for 1 December raises `AsOfError` with `sources hold data through 2026-12-02` |
| `test_a_failing_sink_leaves_the_frontier_where_it_was` | With `write_files` patched to raise, the run for 2 December fails and the frontier still reads 2026-12-01 |
| `test_a_partial_day_writes_only_orders_before_the_hour` | A partial 2 December cut at 13:00 writes more than 0 orders, all with a local hour below 13, and the frontier stays 2026-12-01 |
| `test_the_full_day_after_a_partial_adds_only_the_rest` | The partial run and the full run of 2 December together change exactly as many orders as the day holds |
| `test_a_partial_day_needs_the_day_before` | A partial 3 December on a frontier of 1 December raises `AsOfError` with `needs the day before to be complete` |
| `test_a_source_without_its_tables_stops_the_run_with_the_error_of_the_database` | On a database without tables `run` raises the `UndefinedTable` of Postgres, so the generator creates none |
| `test_samples_hold_every_source_and_stay_small` | `write_samples` writes the kitchen csv files, the two ops csv files, wallet partitions and a JSON file, no file reaches 200,000 bytes, `orders.csv` holds exactly 200 rows, and every row of `deliveries.csv` has its order in `orders.csv` |

`tests/test_landing.py`, 4 tests on `ingestion/landing.py`. Snapshots go to pytest's `tmp_path` folder:

| Test | Asserts |
|---|---|
| `test_a_snapshot_is_written_once_and_never_overwritten` | The first write returns a path ending `fx/as_of=2026-12-01.json`, a second write for the same feed and day returns `None`, and the file still holds the first rows |
| `test_a_refetch_adds_a_sequence_and_reading_takes_the_latest` | A write with `refetch=True` lands in `as_of=2026-12-01.r1.json`, `read_snapshot` returns that copy, and `_meta` holds exactly `schema_version`, `key`, `as_of`, `generated_at` and `source` |
| `test_an_interrupted_write_leaves_no_snapshot` | With `json.dump` raising half-way, neither `snapshots` nor `read_snapshot` finds anything, and a second write for the same day without `refetch` returns `fx/as_of=2026-12-01.json` |
| `test_an_empty_answer_writes_nothing` | No rows raises `EmptyFeedError` with `fx returned no rows for 2026-12-01`, and the feed folder does not exist afterwards |

`tests/test_fetch.py`, 19 tests on `ingestion/fetch_market.py` and `ingestion/fetch_sheets.py`. None calls a provider:
the weather and rate answers are the two files under `tests/fixtures/feeds/`, captured once from the providers, and
the sheet is the `FakeBook` of `conftest.py`:

| Test | Asserts |
|---|---|
| `test_holidays_cover_two_years_and_include_the_lunar_new_year` | For as-of 1 December 2026 the first holiday is in January 2026, the last in 2027, and at least four fall between 25 January and 20 February 2027 |
| `test_each_feed_parses_its_captured_answer`, twice | The captured weather answer gives one row, 2026-12-01 with 33.9, 25.3 and 0.0. The captured rate answer gives one row, 2026-12-01 with 25894.0 |
| `test_a_day_that_has_not_finished_is_refused_before_any_feed` | As-of 2999-01-01 exits with `2999-01-01 has not finished` on stderr and the root folder stays empty |
| `test_today_in_the_business_time_zone_has_not_finished` | With the clock fixed at 2026-12-01 23:30 UTC, which is 06:30 on 2 December in Ho Chi Minh City, as-of 2 December is refused and as-of 1 December is fetched |
| `test_a_day_without_readings_gives_no_weather_row` | A weather answer whose three readings are null gives no row, so nothing is written for that day |
| `test_one_failing_feed_does_not_stop_the_others` | With `gold` raising and asked for first, the run returns 3, the `fx` snapshot exists and no `gold` folder does |
| `test_a_refetch_gets_past_a_snapshot_that_cannot_be_read` | On a snapshot file cut off mid-write, a plain run returns 3, a run with `--refetch` returns 0, and reading then gives the new rate |
| `test_a_renamed_sheet_column_is_named` | A targets tab whose column is `kitchen` raises `SheetShapeError` with `tab monthly_targets lacks column kitchen_id` |
| `test_a_blank_header_cell_is_named` | A targets tab with a blank cell between `kitchen_id` and `platform` raises `SheetShapeError` with `tab monthly_targets has a blank header cell` |
| `test_a_tab_with_only_its_header_is_named` | A targets tab with its header and no data row raises `SheetShapeError` with `tab monthly_targets lacks a data row` |
| `test_the_sheet_reader_snapshots_both_tabs_once` | Through `main`: the first run writes `ops_monthly_targets` and `ops_trailing_4w_rating` and returns 0, a second run writes nothing more, and a renamed column returns 2 and creates no folder. Every run opens the sheet with read-only scopes |
| `test_a_refetch_of_the_sheet_writes_the_next_copy_of_both_tabs` | After a first run of `main`, a run with `--refetch` returns 0 and writes `as_of=2026-12-01.r1.json` for both tabs |
| `test_an_empty_tab_lacks_its_first_column` | An empty book raises `SheetShapeError` with `tab monthly_targets lacks column month` |

`tests/test_fivetran.py`, 11 tests on `ingestion/fivetran.py`. `FakeFivetran` answers in the shape of Fivetran's REST page and no request is made:

| Test | Asserts |
|---|---|
| `test_wait_returns_the_first_sync_after_the_trigger` | A sync that succeeded before the trigger is passed over, and the time of the next one is returned |
| `test_wait_gives_up_with_a_message_that_names_the_connection` | When only the old sync is seen within `timeout_s`, `SyncTimeout` names the connection |
| `test_a_connection_that_never_synced_is_waited_for` | An empty `succeeded_at` counts as no sync yet |
| `test_a_sync_that_failed_after_the_trigger_is_not_waited_out` | A `failed_at` later than the trigger raises `SyncFailed` with the connection and the time |
| `test_a_failure_from_before_the_trigger_does_not_count` | An older `failed_at` is passed over and the next good sync is returned |
| `test_slow_answers_count_towards_the_limit` | With answers that take 25 seconds, a limit of 120 seconds ends the wait after at most one request more |
| `test_trigger_asks_for_a_sync_and_leaves_a_running_one_alone`, 2 cases | The request goes to `/v1/connections/<id>/sync` with `force` false, and `STARTED` and `ALREADY_RUNNING` both go on to the wait |
| `test_a_paused_connection_stops_the_step_at_once` | The answer `PAUSED` raises an error with the connection and the answer, so nobody waits 30 minutes |
| `test_main_signs_in_and_prints_the_sync_time` | The key and the secret go into the basic sign-in of the session, and the line names the connection, the time and the as-of |
| `test_a_failed_request_prints_no_credential` | A request that raises an error with the key and the secret in its text returns 1 and prints only the kind of error and the status |

`tests/test_schema_notice.py`, 9 tests on `tools/schema_notice.py`. The warehouse and Slack are stand-ins. The columns of the migrations are read by `columns_in` of `tools/source_schema.py`, which `tests/test_source_schema.py` holds against Postgres:

| Test | Asserts |
|---|---|
| `test_a_new_column_is_a_notice_and_a_missing_one_is_a_problem` | The exact sentence of each, and a column that starts with `_` is in neither |
| `test_a_table_missing_from_raw_lacks_each_declared_column` | A table that is gone gives one problem per declared column |
| `test_every_column_of_the_raw_tables_is_declared` | The 18 tables of `supabase/migrations/` and `snowflake/setup/06_raw_tables.sql` and their columns are the ones in `dbt/models/bronze/_bronze__sources.yml`, so a fresh account gives no notice. A column that a migration adds without its declaration fails it |
| `test_a_column_that_a_later_migration_adds_is_read` | Two columns that one `alter table` adds are both read |
| `test_the_names_of_the_database_and_the_kitchen_schema_come_from_the_environment` | `KITCHEN_SCHEMA` and the database replace the names in a manifest that was built without them |
| `test_a_notice_goes_to_slack_on_prod_and_a_post_that_fails_changes_nothing` | One query, one post with the date and the notice, and a failed post leaves the code at 0 and prints no address |
| `test_the_test_stack_prints_the_notice_and_posts_nothing` | With `PLATFORM_ENV` at `test` the notice is printed only |
| `test_a_night_with_a_missing_column_prints_the_new_ones_and_posts_nothing` | With a new and a missing column both are printed, the code is 1 and nothing is posted, so the retries do not repeat the notice |
| `test_a_missing_column_stops_the_run` | A declared column that raw lacks returns 1 |

`tests/test_compose.py`, 3 tests on `ops/compose/docker-compose.yml` and `ops/compose/.env.example`, read as text:

| Test | Asserts |
|---|---|
| `test_only_the_airflow_ui_has_a_port_and_only_on_the_machine_itself` | One service publishes a port, and it is bound to `127.0.0.1` |
| `test_the_example_names_every_variable_and_holds_no_value` | Every variable of the Compose file and the two alert connections are in the example, and each line ends at the equals sign |
| `test_the_files_a_task_writes_outlive_the_container` | The landing folder, the send ledger and the daily parity files are folders of the machine, mounted where the scheduler looks for them |

`tests/test_maintenance.py`, 7 tests on `ops/maintenance/` and `tools/clone_test.py`, with a fake connection:

| Test | Asserts |
|---|---|
| `test_disk_check_speaks_only_above_the_limit` | 79 of 100 is no problem, and 83 of 100 reads `disk is 83 percent full, above 80` |
| `test_a_full_disk_under_the_landing_folder_fails_the_step` | `main` measures the disk of `PLATFORM_LANDING_ROOT`, prints the problem and returns 1 |
| `test_shell_scripts_stop_on_the_first_error` | The second line of every script under `ops/` is `set -euo pipefail`, and there is at least one script |
| `test_each_request_of_the_dump_has_a_time_limit` | The two `curl` calls of `dump_metadata.sh` have `--max-time`, 60 seconds for the token and 600 for the upload |
| `test_production_replaces_both_test_databases_and_lets_the_loader_into_the_raw_one` | Three statements as `PLATFORM_TRANSFORMER`: `ANALYTICS_TEST` from `ANALYTICS`, `RAW_TEST` from `RAW`, and the usage of `RAW_TEST` for `PLATFORM_LOADER` |
| `test_only_production_may_replace_the_test_databases`, 2 cases | With `PLATFORM_ENV` at `test` or not set, `clone_test.py` says why, returns 1 and opens no connection |

`tests/test_ops_scripts.py`, 41 tests on `ops/deploy/`, `ops/test/run.sh`, `ops/compose/test.env.example` and `.github/workflows/deploy.yml`. The scripts run on real git repositories in a temporary folder, with stand-ins for `docker`, `az`, `dbt` and `python`:

| Test | Asserts |
|---|---|
| `test_apply_refuses_during_a_run_and_rolls_back_on_failure` | The three messages are in `apply.sh`, and it asks for active runs before it pulls |
| `test_no_ops_script_forces_or_names_a_place` | No script under `ops/` holds `--force`, a hard reset to the origin or an address. The address where every Azure machine asks for its identity is allowed |
| `test_a_deploy_checks_the_new_image_and_builds_with_it` | The commands in their order, each with the new image, then the checkout at the commit and only the line of the image changed in `.env` |
| `test_a_deploy_during_a_run_names_the_run_and_changes_nothing` | The run and the refusal are printed, and the checkout and the image stay |
| `test_a_deploy_without_a_running_stack_says_so` | The last line is `DEPLOY FAILED:` with the reason, and nothing after the first command runs |
| `test_a_deploy_without_an_image_to_go_back_to_says_so` | The same for an env file without the line `AIRFLOW_IMAGE`, and the checkout stays |
| `test_a_failed_step_brings_back_the_commit_the_image_and_a_changed_view`, 5 cases | A failure in step 4, 5 or 6 names the step, the commit and the image are the ones from before, and the old image creates the semantic view again after step 6 only |
| `test_a_commit_that_is_not_ahead_of_the_checkout_is_not_deployed` | An older commit fails at step 3 and pulls nothing |
| `test_a_rollback_that_fails_says_so`, 2 cases | When the old stack does not start or the old view is refused, the message says that the rollback failed too |
| `test_the_test_stack_cannot_point_at_production` | The environment and the two databases in `test.env.example` |
| `test_the_example_of_the_test_stack_names_what_compose_asks_for_and_nothing_unknown` | Each required variable of the Compose file is there, except the image, and no name is missing from `.env.example` |
| `test_what_run_sh_sets_reaches_the_containers` | The Compose file takes the five settings of `run.sh` from the shell. One that stood in the env file alone would keep the value written there |
| `test_a_branch_runs_its_own_image_on_the_test_databases`, 3 cases | The image of the last commit of the branch, the test databases, no parity and no report even when the shell names production, the commands in their order, the exit code of a failed run, and `--keep` |
| `test_nothing_is_deployed_before_the_settings_are_complete` | The triggers, the needs, conditions and environments of the four jobs |
| `test_the_summary_names_each_setting_that_is_missing`, 5 cases | One line names exactly the missing secrets, and with none missing the output is `complete=true` |
| `test_the_public_log_masks_the_names_of_the_cloud_and_the_machine` | `deploy.yml` reads no variable, and the seven names come from secrets |
| `test_the_job_log_holds_the_result_and_the_machine_keeps_the_rest`, 4 cases | The command sent to the machine is run on a stand-in for `apply.sh`: the job prints one `DEPLOY` line and nothing else, the log file holds all of it, and only `DEPLOYED <commit>` with the whole commit passes the job |
| `test_git_ignores_the_log_of_a_deploy` | `ops/deploy/logs/` is ignored |
| `test_a_commit_without_an_image_is_not_sent_to_the_machine`, 2 cases | The first step fails with `DEPLOY FAILED: no image for <commit>`, and the name of the image is the one `ci.yml` pushes |
| `test_a_push_to_staging_builds_every_model_and_checks_the_access`, 3 cases | The two commands, and a failed as-of or build stops the job |
| `test_the_docs_publish_the_production_manifest_where_ci_downloads_it` | The path in `ci.yml` and the published folder lead to the manifest of a parse for `prod` |
| `test_the_published_docs_show_a_stand_in_for_the_salt` | The docs job has a made-up salt, and only the staging job reads a secret one |
| `test_the_image_holds_every_file_the_deploy_runs_in_it` | The Dockerfile copies the tools, the knowledge base, dbt, the semantic view file and the migrations of the source database, and `.dockerignore` lets them through |

`tests/test_ci_tools.py`, 121 tests on `tools/structure.py`, `tools/detect.py`, `tools/lint.py`, `tools/ci_report.py`, `tools/latest_as_of.py`, `tools/drop_ci_schemas.py`, the two workflows and the setup action:

| Test | Asserts |
|---|---|
| `test_every_path_maps_to_one_unit`, 20 cases | Each of 20 sample paths gets the expected unit, for example `kb/_template/metric.md` is `kb` and `migration/export_history.py` is `migration` |
| `test_a_kb_change_skips_the_dbt_rounds` | One KB metric file runs test, gate, ground, eval and nothing else, for area `savings`, with no contract check |
| `test_a_golden_case_change_runs_lint_test_gate_and_eval_for_its_area` | One golden case runs lint, test, gate and eval for its area, and no KB area |
| `test_a_change_to_a_file_the_tests_read_runs_the_test_round`, 4 cases | A dbt macro, `kb/rules.md`, a golden case and the case template each put their unit in the test round |
| `test_a_snowflake_setup_change_runs_the_test_round_only` | `snowflake/setup/04_grants.sql` runs the test round and no other |
| `test_a_plugin_change_runs_the_test_round_only` | The glossary of the plugin runs the test round and no other |
| `test_a_change_to_the_image_or_its_stack_runs_lint_test_and_the_image_check`, 3 cases | A DAG file, the Compose file and `.dockerignore` each run lint, test and `dag_check` and no other round |
| `test_a_pull_request_does_not_build_the_image_for_a_model_the_kb_the_loaders_or_a_page`, 4 cases | On a pull request a model, a KB rule, a loader and a page leave `dag_check` out |
| `test_every_push_to_main_builds_the_image_and_adds_no_other_round`, 5 cases | On `main` the same four, and a push without a changed file, run `dag_check`, and the other rounds are those of a pull request |
| `test_detect_reads_the_branch_of_the_run` | The workflow passes the ref, and a page changed on `main` gives `true` for `lint`, `test` and `dag_check` |
| `test_a_push_to_main_has_a_group_of_its_own_and_a_pull_request_replaces_its_older_run` | The two expressions of `concurrency` |
| `test_a_renamed_file_is_routed_by_its_old_path_too` | In a small git repo, a DAG file moved to `ingestion/` puts both paths in the plan and runs `dag_check` |
| `test_a_make_target_that_reads_the_manifest_parses_first`, 3 cases | `gate`, `ground` and `eval` of the Makefile depend on `parse` |
| `test_the_workflow_has_a_job_for_every_round_and_the_report_waits_for_it` | The jobs, the outputs of `detect`, the `needs` of `report` and the rows of the report name the same rounds. `image` is a job and no round |
| `test_ci_runs_on_a_pull_request_to_staging_or_main` | The two branches of the trigger |
| `test_a_key_reaches_the_runner_as_a_file_only_when_the_account_is_set` | The step of the setup action runs with a made-up key: the file holds it, the variables name the CI user, its role and the path, and nothing is printed |
| `test_dbt_ci_waits_for_the_gate_and_runs_for_a_pull_request_with_a_warehouse` | The `needs`, each part of the `if` and the name of the schema |
| `test_dbt_ci_builds_what_changed_and_everything_without_a_production_manifest`, 6 cases | The step runs with stand-ins for `curl`, `python` and `dbt`: 200 clones and builds what changed, 404 builds everything, 503 fails before any build, and a failed clone, build or as-of fails the step |
| `test_the_latest_as_of_is_the_last_day_in_the_load_log`, 2 cases | `tools/latest_as_of.py` prints the date, and an empty log returns 1 with its message on the error stream |
| `test_the_lint_job_runs_shellcheck_on_every_script_under_ops` | The step passes every script under `ops/` on, a finding fails it, it runs after a failed `tools/lint.py` too, and the report reads the finding as a problem and keeps the count of the lint round |
| `test_the_live_eval_signs_in_to_snowflake_only_when_the_account_is_set` | The condition of the live step and the two secrets it hands to the setup action |
| `test_the_image_is_published_only_from_this_repo_and_when_the_variable_says_so` | The jobs it waits for, the condition, and `image` as the only job that may write packages |
| `test_the_published_image_is_the_file_dag_check_saved_after_its_checks` | `dag_check` saves the image after its checks, `image` builds nothing, and its step loads, tags and pushes with the token on standard input |
| `test_the_report_downloads_the_plan_and_the_logs_and_not_the_image` | The pattern of the download and the names of all uploads |
| `test_a_closed_pull_request_drops_its_schemas_only_when_the_account_is_set` | The trigger, the shared concurrency group, and the line `pr_cleanup.yml` writes without a secret |
| `test_the_cleanup_drops_the_schemas_of_its_pull_request_and_of_no_other` | The query of `tools/drop_ci_schemas.py` for pull request 7 cannot match `PR_70_GOLD`, and each schema found is dropped |
| `test_an_image_build_leaves_no_artifact_for_the_report_to_download` | Each step that builds an image sets `DOCKER_BUILD_RECORD_UPLOAD` to false |
| `test_the_image_check_expects_the_dags_of_each_environment` | The two lists in `dag_check` are the chains that `enabled` gives for `test` and for `prod` |
| `test_the_image_check_lists_the_dags_of_each_environment_from_an_empty_database` | The function that lists the DAGs starts a container and migrates its database each time |
| `test_a_page_change_runs_lint_and_test`, 3 cases | `docs/erd.md`, `README.md` and the skill `answer-from-kb` each run lint and test and no other round |
| `test_a_migration_change_runs_lint_and_test` | `migration/export_history.py` runs lint and test and no other round |
| `test_a_dbt_change_runs_the_gate_round` | The SQL of `fct_orders` puts `dbt` in the gate round and in `dbt_ci` |
| `test_an_ops_change_runs_lint_and_test` | `ops/deploy/apply.sh` puts `ops` in the lint and the test round |
| `test_an_ingestion_change_runs_the_test_round` | `ingestion/generator.py` puts `ingestion` in the test round |
| `test_a_tooling_change_runs_every_round_on_every_area` | `tools/detect.py` runs all eight rounds on every area, contracts included |
| `test_downstream_models_route_to_their_kb_area` | With a small hand-made manifest, a staging model reaches `fct_orders` and exposure `daily_report`, and the plan runs lint, test, structure, gate, ground, eval for `kitchen_ops`, and its `model_reach` field lists the two models the file reaches |
| `test_a_project_file_counts_every_model_as_reached` | `dbt/dbt_project.yml` sets `dbt.all` and selects every area |
| `test_a_source_change_reaches_the_savings_marts_in_the_real_manifest` | In the real manifest, `stg_wallet__transactions` reaches three savings models, does not reach `fct_orders`, selects `savings` only |
| `test_model_reach_keeps_what_moves_numbers_and_falls_back_to_the_file_name_of_a_model` | Of a model SQL file, a model YAML file, a singular test, `packages.yml` and a KB file, only the model SQL file gets an entry. Without a manifest, and with one that does not know the file, the entry is the file's own name |
| `test_a_project_file_and_a_macro_reach_every_documented_gold_table`, 6 cases | `dbt_project.yml`, a macro and a macro in a subfolder, each without a manifest and with one that does not know the file |
| `test_a_seed_the_manifest_does_not_hold_reaches_nothing_and_without_a_manifest_everything` | A seed that a fresh manifest does not hold is not part of the build and owes no entry; without a manifest it reaches every documented gold table |
| `test_a_seed_reaches_the_models_that_read_it` | With a small hand-made manifest a seed reaches the model that reads it, and nothing when no model does |
| `test_the_gate_asks_every_area_for_an_entry_when_the_project_file_changes` | A plan that holds `dbt_project.yml` and no new heading gives one problem per area |
| `test_new_changelog_entries_are_the_headings_a_diff_adds` | From a hand-written diff of two changelogs, the plan field holds the one added heading under `savings`. A removed heading and a heading under a deleted file are left out |
| `test_codeowners_uses_only_patterns_detect_understands` | Every CODEOWNERS pattern is `*` or `/folder/`, and a savings KB file is owned by the listed owner |
| `test_lint_rejects_broken_yaml_and_python` | One broken YAML and one broken Python file give exactly 2 problems |
| `test_lint_reports_a_sqlfluff_that_did_not_run` | With a dialect that does not exist, the one problem holds sqlfluff's own error on one line |
| `test_lint_reports_a_file_sqlfluff_left_out` | Of two files, one over the size limit, the problem says 1 of 2 and names the file |
| `test_the_sqlfluff_config_leaves_no_way_around_a_rule`, 3 cases | With the repo's `.sqlfluff`, an error behind `-- noqa`, one in a file over 20,000 bytes and a subquery in `from` are each reported |
| `test_lint_refuses_a_sql_file_that_sets_sqlfluff_from_inside`, 2 cases | A line `-- sqlfluff:...` in a SQL file, which would change the config for that file alone, is a problem |
| `test_lint_parses_golden_sql_as_snowflake`, 2 cases | A golden case whose `expected_sql` is `select from where`, and one that names its table in backticks, each give 1 problem naming `expected_sql` |
| `test_lint_reports_a_broken_port_rule` | A Python file that imports the Snowflake client gives 1 problem, rule R4 |
| `test_lint_reports_a_task_number_in_any_file`, 3 cases | The singular, the plural and a file name with a number each give 1 problem with the line, in a Markdown page |
| `test_lint_leaves_the_word_task_alone` | A sentence with "a task 20 seconds later" and `task-failed` gives none |
| `test_lint_reports_a_bigquery_form_in_a_golden_case`, 3 cases | `safe_divide(`, `date_trunc(` with the date first and `interval 6 day` each give 1 problem. The Snowflake forms of the last two in the other query give none |
| `test_report_shows_each_round_why_it_ran_and_what_stopped` | For a KB change with a failed gate: lint row says skipped, gate row says failed with its summary, ground row says not run, the problem and the owner are listed, and the last line says whom to ask for a review |
| `test_report_says_when_the_live_eval_had_no_warehouse` | A passed eval with no live log adds the row that names the missing `SNOWFLAKE_ACCOUNT` |
| `test_report_says_why_no_changed_model_was_built`, 2 cases | A skipped `dbt_ci` names the missing secret, and with the secret it names the pull request and the rounds it waits for |
| `test_report_says_whether_the_image_was_published`, 5 cases | Not published, a round before it failed, pushed, failed to push, and not needed each have their line |
| `test_structure_prints_the_rows_behind_a_failed_check_and_the_error_of_a_broken_one` | From hand-made run results, a check that did not pass prints the non-null columns of each row of its table, a passed check prints nothing, and a model that errored prints its message |
| `test_report_without_a_plan_points_at_detect` | With no plan the report says detect did not finish |

`tests/test_kb_gates.py`, 34 tests on `tools/gate.py`, `tools/ground.py`, `tools/kb.py`:

| Test | Asserts |
|---|---|
| `test_every_area_passes_the_gate` | The committed KB has no area problem and no term clash |
| `test_contracts_and_ground_pass` | The committed KB has no contract problem and no ground problem |
| `test_column_refs_skip_functions_keywords_and_strings` | `sum(orders) - sum(completed_orders)` reads `orders` and `completed_orders`. `kitchen_id = 'all' and platform is not null` reads `kitchen_id` and `platform` |
| `test_gate_catches_a_formula_reading_an_undeclared_column` | Rule G12 fires |
| `test_gate_catches_a_source_contract_table_that_drifts` | Rule G13 fires |
| `test_gate_catches_a_ratio_without_a_denominator` | Rule G11 fires |
| `test_gate_catches_a_missing_section_and_a_placeholder` | Rules G5 and G9 fire |
| `test_gate_catches_an_atom_the_index_does_not_link` | Rule G15 fires |
| `test_gate_catches_an_area_without_a_table` | The savings area without its table atoms is reported |
| `test_gate_catches_owners_that_differ_from_codeowners` | Rule G18 fires |
| `test_gate_catches_a_synonym_claimed_by_two_metrics` | Rule G20 fires |
| `test_gate_catches_a_changed_gold_model_without_a_new_changelog_entry` | Rule G24 fires once for `fct_savings_daily` when no heading is new, when the new entry names another table, and when the new heading belongs to another area. It is silent when the new entry names the model |
| `test_gate_catches_a_changed_silver_model_that_feeds_gold_without_a_new_changelog_entry` | A silver file that reaches `dim_account` and `fct_savings_daily` owes both: the message names both and prints both links, names only `dim_account` once a new entry covers the other, and is silent when new entries cover both. A model that reaches no documented gold table owes nothing |
| `test_gate_catches_a_changelog_entry_pasted_and_left_unfilled` | Rule G25 fires |
| `test_gate_catches_a_bigquery_form_in_the_code_of_an_atom`, 4 cases | Rule G26 fires for a function, a `date_trunc(` with the date first, an interval without quotes and a table in backticks |
| `test_gate_catches_a_bigquery_form_in_a_formula` | Rule G26 fires for `countif(` in the numerator of a metric |
| `test_a_metric_may_leave_serve_out_and_may_not_give_it_another_value` | An atom without `serve` passes, and `serve: cube` is reported |
| `test_gate_catches_a_semantic_view_that_the_kb_no_longer_generates` | Rule G27 is silent on the committed KB and fires when the numerator of `orders` changes in a copy of it |
| `test_the_gate_round_fails_on_a_stale_semantic_view` | The round itself returns 1 and prints rule G27 when the generated file is not there |
| `test_gate_catches_a_glossary_that_the_kb_no_longer_generates` | Rule G28 is silent on the committed KB and fires when a gotcha that `on_time_rate` links changes in a copy of it |
| `test_the_gate_round_fails_on_a_stale_glossary` | The round itself returns 1 and prints rule G28 when the generated file is not there |
| `test_contract_gate_catches_a_gold_model_without_a_table_atom` | Rule G3 fires for `fct_orders` when only the savings area is loaded |
| `test_ground_catches_a_renamed_contract_column` | Rules R2 and R4 fire when `aum_end` becomes `balance_end` in the contract |
| `test_ground_catches_a_changed_column_type` | Rule R5 fires when a contract type becomes `float64` |
| `test_gate_catches_a_table_atom_without_its_load_sources` | Rule G4 fires when `load_sources` leaves the frontmatter |
| `test_ground_catches_a_table_atom_that_does_not_say_what_feeds_it`, 3 cases | Rule R8 fires for an empty value, an empty list and a name that stands outside a list |
| `test_ground_catches_a_load_source_that_nobody_measures` | Rule R8 names the unknown source and the known ones, and is silent on `none` |
| `test_the_known_load_sources_are_the_accepted_values_of_the_health_model` | The names come from the manifest and are the four feeds |
| `test_the_ground_round_fails_on_an_unknown_load_source` | The round itself returns 1 and prints rule R8 |

`tests/test_eval_golden.py`, 178 tests on `tools/eval_golden.py`. The live ones replace `connect` and `scalar` of `tools/sf.py`, and the agent ones replace the model too, so no warehouse and no model is reached:

| Test | Asserts |
|---|---|
| `test_every_golden_case_passes_offline` | The committed cases have no problem and number at least 38 |
| `test_check_sql_that_reads_gold_is_rejected` | Rule E9 fires |
| `test_expected_sql_must_read_the_metric_model` | Rule E7 fires |
| `test_case_must_match_the_template_keys` | Rule E1 fires |
| `test_refusal_for_a_metric_the_kb_defines_is_stale` | Rule E4 fires |
| `test_a_metric_with_one_case_fails_coverage` | Rule E11 fires |
| `test_live_comparison_tolerates_rounding_but_not_a_wrong_answer` | 1,000,000.00 matches 1,000,004.0; 1000 does not match 1100; equal strings match, different strings do not; two missing values do not match |
| `test_answers_are_equal_within_half_a_percent_or_one_step_of_four_decimals`, 10 cases | 0.0401 matches 0.04 and 0.0379 does not; 100.4 matches 100 and 101 does not; 0 matches 0; a date or a list of rows never matches a number |
| `test_a_case_reading_the_clock_is_reported`, 5 cases | `current_date`, `CURRENT_DATE`, `current_timestamp()`, `getdate()` and `systimestamp()` put into K04: rule E15 fires for each |
| `test_render_fills_the_as_of_date` | A query with `{gold}` and `{as_of}` renders with the schema name and `date '2026-12-01'` |
| `test_live_without_an_as_of_is_refused` | `--live` alone ends with exit code 2, before any query |
| `test_a_mistyped_as_of_is_refused` | `--as-of 2026-13-45` ends with exit code 2 |
| `test_each_target_reads_the_schemas_dbt_builds`, 3 cases | `dev`, `staging` and `prod` read the database and schemas that dbt builds for that target |
| `test_a_case_whose_two_answers_differ_fails_the_live_run` | One case with another answer from gold gives exit code 1 and a line with both answers |
| `test_a_second_run_for_the_same_day_keeps_the_first_result` | Two runs with `latest` leave two result files, each with the as-of date it found |
| `test_latest_on_an_empty_gold_table_stops_the_run` | Exit code 1, a message that names the empty table, one query sent and no result file |
| `test_the_agent_prompt_holds_the_rules_and_the_area_and_no_golden_case` | The savings prompt holds the rules and the area, ends with the refusal form and holds no key of a golden case |
| `test_the_prompt_reads_the_kb_of_its_area_in_order_and_nothing_else`, 4 cases | For each area the files opened are `kb/rules.md` and the area's own, in the order index, metrics, tables, gotchas |
| `test_a_reply_is_one_read_statement_a_refusal_or_invalid` | One `select` is taken, a refusal is taken, and a `delete`, two statements or plain text are invalid |
| `test_a_statement_that_ends_in_a_semicolon_is_still_one_statement` | A `with` statement is taken and its last semicolon is dropped |
| `test_a_reply_that_is_more_than_one_read_statement_is_invalid`, 13 cases | A chain with `->>`, a change of the session, a procedure, a `delete` and an `insert` after `with`, `select into`, two blocks, a block beside a refusal, another first word, an open block, a block of another language, an empty refusal and an empty reply |
| `test_a_statement_that_reads_beyond_gold_is_invalid`, 50 cases | Each comment marker; a line character inside a comment; a function or a semantic view as a source, a parser directive at the start, in the middle and at the end; silver, raw and unnamed tables, also after a comma, a comment or in a subquery; query history, a stage, an earlier result, `identifier`, `system$` and AI functions, a sequence, the clock and text that is no SQL; a `$tag$` text and a double-quoted name that hide a subquery, `setvariable`, a clock function with a comment before its bracket or in double quotes, the stand-in name `gold_schema` and time travel |
| `test_the_gate_takes_every_expected_statement`, 36 cases | The 32 expected statements pass, and so do a `with` name, `extract(month from ...)`, a comma join of two gold tables and a subquery |
| `test_a_miss_names_the_table_and_the_column_the_agent_did_not_read` | The missing table, the extra table and the missing column are listed |
| `test_render_leaves_other_braces_as_the_agent_wrote_them` | Only `{gold}`, `{silver}` and `{as_of}` are filled in, so other braces in a statement stay |
| `test_the_agent_stage_scores_each_outcome_and_judges_only_a_miss_on_the_right_table` | Six cases give six outcomes, and the judge is asked about the miss only |
| `test_a_query_that_fails_on_the_warehouse_is_an_error_for_that_case_only` | The first case is an error with the message, and the second still matches |
| `test_only_the_sql_of_an_answerable_case_reaches_the_warehouse` | An invalid reply, a refusal and a statement for a refusal case send no query |
| `test_a_miss_on_the_wrong_table_is_not_judged_and_a_failed_judge_leaves_the_miss` | Both cases stay a miss without marks, and the failed judge prints one line |
| `test_the_agent_runs_as_the_analyst_with_a_timeout_and_keeps_every_reply` | The role, the warehouse and the timeout come before the agent's statement; the summary, the tokens and all 38 replies are kept |
| `test_a_reply_that_cannot_be_read_is_not_blamed_on_the_model_call` | A failure of the parser is reported as the reading of the reply |
| `test_an_error_says_which_query_failed`, 2 cases | The message starts with the agent's query or the expected query |
| `test_an_answer_of_another_type_or_shape_is_a_miss_with_its_link` | A date and a result of two rows are a miss, with the schema link and the marks |
| `test_the_kb_text_is_the_cached_block_of_every_question` | Each request holds the KB text in a block marked for the cache, and the question in a second block without the mark |
| `test_the_run_stops_when_its_tokens_pass_the_cap_and_asks_every_area_first` | With a cap of 4,000 tokens D01, K01, M01 and S01 are asked, 34 cases are not, the exit code is 1 and the four results are kept |
| `test_a_cap_reached_before_the_judge_stops_the_run_and_keeps_the_miss` | The judge is not asked, the miss is kept, and the summary and the exit code show the cap |
| `test_a_cap_that_is_not_a_number_opens_nothing` | `300k` gives exit code 1 and a message, no connection and no request |
| `test_a_kb_commit_that_cannot_be_read_stops_the_run_before_any_question` | The commit is read first, so no reply is paid for and lost |
| `test_a_run_in_which_every_reply_is_cut_off_exits_with_1` | A reply cut off at the token limit is an error, even when it looks like a refusal |
| `test_the_agent_stage_without_a_key_or_a_model_opens_nothing`, 2 cases | An empty key or model gives exit code 1, no connection and no request |
| `test_the_agent_stage_needs_an_as_of_and_a_target_and_runs_alone`, 3 cases | `--agent` without `--as-of`, without `--target` or with `--live` ends with exit code 2 and says why |
| `test_the_agent_stage_on_dev_is_refused_before_any_connection` | `--target dev` ends with exit code 2 and says that the role has no grant there, with no connection and no request |
| `test_a_statement_refused_for_a_missing_privilege_stops_the_run`, 8 cases | Four messages of the warehouse, each on the agent's query and on the expected one: the run stops after four requests with exit code 1 and keeps the message |
| `test_a_name_the_model_made_up_does_not_stop_the_run`, 5 cases | A refused object, view or function that is no gold model, or that has no schema, is an error of that case, and every case is asked |
| `test_a_warehouse_that_refuses_every_statement_stops_the_run`, 4 cases | A message that names a resource monitor and three messages of an expired session: the run stops after four requests with exit code 1 and names the reason |
| `test_a_model_call_that_is_not_authorized_is_an_error_of_that_call` | The words "not authorized" from the model provider do not count as a missing privilege on the warehouse |

`tests/test_daily_report.py`, 21 tests on `report/daily_report.py` and `report/ledger.py`. The frames come from `report/fixtures/`, and stand-ins
take the place of the chat webhook and the mail server:

| Test | Asserts |
|---|---|
| `test_the_first_block_is_net_revenue_against_target_per_kitchen` | The block stands before the savings, has one row per kitchen and a total, and each attainment is a ratio of sums |
| `test_the_email_carries_its_styles_inline` | The HTML has `style` attributes and neither a `<style>` element nor a `<link>` |
| `test_report_renders_every_section` | The HTML holds both section titles, the flows are Cash in, Cash out, Net flow, deposit conversion is 0.24 and cancel rate 0.04 on the fixture |
| `test_chat_card_is_one_summary_block` | The chat card has one key, `text`, and starts with the as-of date |
| `test_report_waits_for_late_data` | With the last savings day missing, or a target table that stands at an earlier day, `is_ready` is false |
| `test_a_report_without_an_as_of_is_refused` | A call without `--as-of` exits with `required: --as-of` before the warehouse is asked for anything |
| `test_deliver_twice_sends_each_channel_once` | The second call for the same as-of sends nothing |
| `test_retry_after_an_email_failure_sends_only_the_email` | The chat card is recorded before the email fails, so the retry leaves it out |
| `test_a_ledger_entry_is_written_once` | The entry holds the as-of, channel, digest and time of the send in UTC, and a second write is refused |
| `test_a_refused_chat_card_does_not_print_the_webhook` | The error names the status and not the address, which is a secret |
| `test_a_chat_failure_does_not_hold_back_the_email` | The email is sent and recorded, and then the chat error is raised |
| `test_an_email_refused_for_one_recipient_fails_and_is_not_sent_again` | When the mail server takes the message for some recipients only, the send is recorded and then fails with the number refused. A retry of the same as-of sends nothing and returns 0, so the refusal shows only in the output of the first attempt |
| `test_fixture_frames_are_never_sent` | `--frames fixture` with `REPORT_MODE=send` ends with exit code 2 and sends nothing |
| `test_send_without_a_channel_returns_1_and_with_one_names_the_other` | A missing channel is named. With one left the code is 0, with none it is 1 |
| `test_dry_run_sends_nothing_and_records_nothing` | The HTML file is written, with no post, no mail and no ledger entry. The card and the channels it would send are printed |
| `test_a_second_run_in_send_mode_sends_nothing_new` | `main` returns 0 twice with `REPORT_MODE=send`, and each channel is sent once |
| `test_a_report_on_late_data_returns_1_and_sends_nothing` | The reason is printed and the code is 1 |
| `test_a_mistyped_report_mode_is_refused` | `REPORT_MODE=sent` ends with exit code 2 and names the two values |
| `test_the_report_reads_gold_on_snowflake` | The five queries go through `tools/sf.py` and name the database of `DW_DATABASE`. The fifth counts the completed orders of the last 7 days in `fct_orders` that have no delivery yet |
| `test_waiting_deliveries_are_named_beside_the_numbers_they_can_change` | With 31 waiting orders the HTML and the chat card hold one line that names them and says the on-time rate and the delivery time can change. No other number of the kitchen block moves |
| `test_without_waiting_deliveries_the_report_prints_no_note` | With none waiting, neither the HTML nor the chat card holds the line or the word `None` |

`tests/test_expected_value.py`, 5 tests on `report/expected_value.py`:

| Test | Asserts |
|---|---|
| `test_ordinary_days_stay_inside_the_band` | More than 90% of days of an ordinary series read `normal` |
| `test_spike_reads_above` | A last day doubled reads `above` |
| `test_drop_reads_below` | A last day cut to 40% reads `below` |
| `test_weekday_pattern_is_learned` | Expected weekday value is more than 1.7 times the expected weekend value |
| `test_net_flow_band_handles_negative_values` | A negative expected net flow still sits between its low and high bound |

`tests/test_platform_dates.py`, 10 tests on `airflow/dags/platform_dates.py`. The module imports nothing
from Airflow, so the tests need no Airflow:

| Test | Asserts |
|---|---|
| `test_as_of_is_the_local_day_before_the_run` | A run with logical date 2026-12-02 00:30 in Vietnam has as-of 2026-12-01 |
| `test_a_utc_logical_date_still_maps_to_the_local_day` | The same instant written in UTC, 2026-12-01 17:30, also gives 2026-12-01 |
| `test_intraday_runs_take_the_local_day_of_the_run` | 2026-12-02 04:00 UTC and 2026-12-01 17:30 UTC both give 2026-12-02 |
| `test_a_simulated_day_is_cut_15_minutes_after_the_run` | A run at 10:45 in Vietnam gives `11:00`, and one at 12:45 UTC gives `20:00` |
| `test_logical_dates_invert_as_of` | The as-of days 30 November and 1 December give the logical dates `2026-12-01T00:30:00+07:00` and `2026-12-02T00:30:00+07:00`, and each maps back to its day |
| `test_a_run_without_a_logical_date_has_no_as_of`, 3 cases | `as_of_for`, `as_of_today` and `until_for` raise `ValueError` for `None`, and the text says the run has no logical date |
| `test_the_command_line_prints_one_logical_date_per_line` | `main` with two days returns 0 and prints the two logical dates, one per line |
| `test_a_range_that_runs_backwards_is_refused` | `main` with FIRST after LAST ends with exit code 2 and `FIRST is after LAST` on stderr |

`tests/test_dags.py`, 32 tests on `airflow/dags/platform_tasks.py`, the six DAGs as lists of steps, and on the text of the DAG
files. The module imports nothing from Airflow. The DAG files and `platform_common.py` do, so no test on the laptop imports them:

| Test | Asserts |
|---|---|
| `test_the_daily_chain_is_in_the_designed_order` | The eleven steps of `platform_daily`, in order |
| `test_every_platform_step_takes_the_as_of` | Each command holds the `as_of` macro, except the steps in `NO_AS_OF`, which do not hold it: `ping`, the three cleanups, `disk_check`, `clone` and `report_mode` |
| `test_only_the_simulators_write_to_a_source` | `generate.py` is in the task `generate` of the two simulators and in no other command |
| `test_only_the_simulators_hold_the_address_of_the_source_database` | The variable `PLATFORM_PG_DSN` and the key file `platform_pg_dsn` are in the commands of the simulators and in no other, and neither the Compose file nor its example names one of them |
| `test_the_day_simulator_checks_the_structure_first_and_writes_whatever_the_check_says` | `source_schema` opens `simulator_day`, `generate` waits for it with `all_done`, and `simulator_intraday` has `generate` only |
| `test_every_chain_is_known` | The six DAG ids, and no other |
| `test_the_test_stack_holds_no_simulator_clone_or_cleanup` | With `PLATFORM_ENV` at `test` or not set only `platform_daily` and `orders_intraday` exist, and with `prod` all six |
| `test_intraday_builds_orders_and_no_aggregate` | `build_orders` names `fct_orders` and no aggregate, and runs only the tests whose tables it builds or reads |
| `test_after_the_cutover_a_report_that_is_not_sent_fails_the_intraday_run`, 2 cases | The last step of `orders_intraday` in production is `report_mode`, without a retry. It runs in bash: `dry-run` gives exit code 1 and the reason, `send` gives 0 |
| `test_the_test_stack_may_leave_the_report_in_dry_run` | Outside `prod` the chain is `freshness_kitchen` and `build_orders` |
| `test_the_intraday_runs_start_after_the_report_is_switched_and_stop_before_it` | In the runbook the switch sets `send` before it unpauses `orders_intraday`, and the rollback pauses the DAG before it sets `dry-run` |
| `test_a_failed_cleanup_stops_no_other_step_of_the_maintenance` | The five steps in order, each starting when the ones before it are done, whatever their result |
| `test_a_cleanup_deletes_old_files_under_one_named_folder` | The exact text of the two `find` commands: a fixed folder, files only, 5 and 30 days, and in the landing folder snapshots only |
| `test_the_dump_is_named_after_the_as_of_of_its_run` | `metadata_dump` passes the `as_of` macro to the script, and `maintenance.py` binds it to `as_of_for` |
| `test_every_file_a_step_runs_is_in_the_image` | Each Python or shell file a command names is in the repo, in a folder the Dockerfile copies |
| `test_the_alert_page_names_every_step` | `docs/alerts.md` names each step of each chain in back ticks |
| `test_every_named_detector_exists` | Each row under "Failures that send no message" in `docs/alerts.md` names a detector in back ticks, and each is a step of a chain, a dbt test or a file under `tools/` |
| `test_the_runbook_ends_the_switch_before_the_first_intraday_load` | The hour in `migration/cutover.md` is the first hour of `orders_intraday` |
| `test_a_failed_parity_stops_the_ping_until_the_task_is_a_success` | With `SHADOW` on, `ping` waits for a success of `parity` alone, and the alert page says how such a run is closed |
| `test_no_command_ends_like_a_template_file` | No command ends in `.sh` or `.bash`, because Airflow would look for a template file of that name and fail |
| `test_no_dag_sets_whether_it_starts_paused` | No file under `airflow/dags` holds `is_paused_upon_creation`, so every DAG starts paused |
| `test_an_outside_feed_cannot_stop_the_run_and_the_sheet_can` | `fetch_market` is soft and uses the pool `public_api`, and `fetch_ops` is not soft |
| `test_no_dag_sets_its_own_failure_callback` | No file under `airflow/dags` holds `on_failure_callback` |
| `test_the_daily_dag_gives_up_after_six_hours` | `platform_daily.py` sets a run timeout of six hours, so a step that hangs does not hold the only run slot until the next night |
| `test_every_other_dag_gives_up_after_two_hours` | The files of the five other DAGs set a run timeout of two hours |
| `test_a_step_behind_a_flag_is_left_out_until_the_flag_is_on` | `parity` needs `SHADOW=on`, and `fetch_market` needs `MARKET_FEEDS` |
| `test_the_test_stack_neither_syncs_nor_pings` | Outside `prod` the chain has no `sync_kitchen` and no `ping`, and every other step stays |
| `test_the_ping_gives_up_after_a_minute` | The exact text of the `ping` command, with `--max-time 60` |
| `test_a_failed_feed_does_not_stop_the_sync_and_a_failed_sheet_does` | With `MARKET_FEEDS` on, `sync_kitchen` waits for `fetch_ops` and `fetch_market` with the rule `all_done_min_one_success`, and the steps around it have `all_success` |
| `test_without_the_feeds_the_daily_chain_is_a_straight_line` | With `MARKET_FEEDS` off each step waits for the one before it with `all_success` |
| `test_a_soft_step_that_opens_a_chain_cannot_stop_it` | The step after it waits for it with `all_done` |

`tests/test_alert_text.py`, 10 tests on `airflow/alert_text.py`, the text of the alerts. The module imports nothing from Airflow:

| Test | Asserts |
|---|---|
| `test_a_failed_task_message_names_what_did_not_run` | The task and the try, the first line of the error, the tasks that did not run, the log and the link to `docs/alerts.md#task-failed` |
| `test_a_failed_task_with_nothing_downstream_has_no_not_run_line` | No `Not run` line for an empty list, and `no error passed` without an error |
| `test_a_long_error_is_cut_to_200_characters` | The error line holds 200 characters of an error of 500 |
| `test_only_the_last_try_alerts` | With two retries only the third try is the last |
| `test_a_run_that_timed_out_says_so_in_words` | `timed_out` is written in words, and a reason the module does not know is shown as it came |
| `test_a_success_is_news_only_after_a_failure_or_a_rerun` | A success gives a reason after a failed run and after a rerun, and none otherwise |
| `test_the_tasks_a_failure_stops_follow_what_each_task_waits_for` | A failed feed stops nothing, a failed ops sheet stops every later task, and a failed `golden_eval` stops the report and the ping |
| `test_the_control_characters_of_slack_are_escaped_and_the_bold_stays` | `&`, `<` and `>` are escaped, and the stars, the back ticks and the quotes stay |
| `test_a_soft_first_task_stops_nothing` | A task that waits with `all_done` is not in the list |
| `test_every_message_links_to_a_section_of_the_guide` | Each link ends in a heading of `docs/alerts.md`, and the page has a section for a missed run |

`tests/test_engine_face.py`, 11 tests on `tools/sf.py` and `tools/bq.py`. No warehouse: the Snowflake connector is
replaced by a recorder or a `MagicMock`:

| Test | Asserts |
|---|---|
| `test_both_engines_show_the_same_read_face` | Both modules have `connect`, `scalar` and `frame`, and both `frame` functions take `conn` and `sql` |
| `test_no_connection_is_opened_without_a_role` | With no `SNOWFLAKE_ROLE` and no role passed, `sf.connect` raises `RuntimeError` and opens nothing |
| `test_an_empty_role_variable_is_refused` | An empty `SNOWFLAKE_ROLE` is refused the same way |
| `test_a_connection_takes_its_role_and_key_and_turns_secondary_roles_off` | `sf.connect("R")` passes the role, `SNOWFLAKE_JWT` and the key path, then runs only `use secondary roles none` |
| `test_an_append_leaves_names_unquoted_and_keeps_logical_types` | `sf.append` passes `quote_identifiers=False` and `use_logical_type=True` |
| `test_snowflake_columns_come_back_in_lower_case` | A frame whose column is `ORDER_ID` comes back as `order_id` |
| `test_a_scalar_of_a_query_without_rows_is_none` | `sf.scalar` returns `None` when the query has no row |
| `test_a_cell_is_one_value_and_a_larger_result_stays_a_list_of_rows`, 4 cases | `sf.cell` returns the value of one row with one column, `None` without a row, and the rows when there is more |

`tests/test_load_raw.py`, 22 tests on `ingestion/load_raw.py` and `snowflake/setup/06_raw_tables.sql`. The warehouse is
`FakeWarehouse`, which records each statement and each appended frame, and `write_pandas` is replaced:

| Test | Asserts |
|---|---|
| `test_the_first_run_takes_every_day_and_the_next_day_takes_two` | With nothing loaded before, no day list is given. A last load of 1 December and as-of 2 December give those two days |
| `test_a_run_after_a_gap_takes_every_day_since_the_last_load` | Last load 1 December, as-of 5 December: all five days |
| `test_a_backfill_of_an_older_day_takes_that_day_and_the_one_before` | As-of 2 December after a load for 5 December: 1 and 2 December |
| `test_a_later_run_after_a_gap_holds_every_transaction_of_the_skipped_days` | The batch after a two-day gap holds every transaction id of 2 and 3 December |
| `test_consecutive_file_batches_redeliver_the_previous_day` | Two batches in a row repeat some transaction ids, together they hold every id, and the second names only the two day folders |
| `test_the_first_run_stops_at_the_as_of_day` | On files through 2 December, a first run for 1 December takes nothing later than 1 December in any of the four tables |
| `test_a_first_run_with_no_partition_names_the_table` | An empty root raises `FileNotFoundError` with `no wallet.accounts partition up to 2026-12-01` |
| `test_a_rerun_for_the_same_day_reads_the_same_two_partitions` | A second run for 2 December reads the same two days and gives an equal frame |
| `test_a_missing_snapshot_is_left_out_not_invented` | With an `fx` snapshot and no `gold` one, only `fx` is returned, and its source file names the snapshot |
| `test_a_refetched_feed_names_the_latest_snapshot` | After a refetch, the rows are the new ones and `_SOURCE_FILE` ends `as_of=2026-12-01.r1.json` |
| `test_a_load_appends_audit_columns_and_then_logs_each_table` | With `RAW_DATABASE=RAW_TEST`, two feeds are appended with one batch id and a UTC `_LOADED_AT`, then one `AUDIT.LOAD_LOG` row per table with its row count |
| `test_a_load_with_nothing_to_append_writes_no_log_row` | No frames: nothing is appended |
| `test_the_last_loaded_day_comes_from_the_log_of_that_source`, 2 cases | The query is `select max(as_of)` from the load log filtered on the source, and its answer is returned, `None` or a date |
| `test_the_command_loads_two_days_of_files_as_the_loader` | `main` connects as `PLATFORM_LOADER`, loads the two days and prints one line per table |
| `test_the_command_names_each_feed_without_a_snapshot` | With only `fx` in the landing folder, four `no snapshot` lines are printed before the one table loaded |
| `test_a_market_run_after_a_gap_loads_every_daily_snapshot_since_the_last_load` | With snapshots for 1 to 4 December, a run for 1 December and then one for 4 December leave all four `fx` days in raw. `holidays`, a full list each day, is loaded once per run |
| `test_the_first_market_run_takes_every_daily_snapshot_up_to_the_as_of_day` | With nothing loaded before, a run for 3 December takes 1 to 3 December and not 4 December |
| `test_the_command_needs_an_as_of_day` | Without `--as-of` the exit code is 2 and no connection is opened |
| `test_every_loaded_table_has_a_raw_name_and_a_create_statement` | Every table the loader can append to is named in the raw tables script, and every source and history table has a raw name |
| `test_the_create_statements_hold_the_columns_the_loader_appends` | Files, snapshots and history are loaded into the stand-in: the columns appended to each table equal the columns of its `create table`, and the three audit columns come last in every table except the load log |
| `test_timestamps_money_and_audit_columns_keep_their_types` | The listed timestamp, money, origin and audit columns are declared with the expected types |

`tests/test_history.py`, 17 tests on `migration/export_history.py` and the history source of `load_raw.py`. The legacy
BigQuery is `FakeLegacy` of `conftest.py`, a DuckDB database that rewrites `date(` to a macro before it runs a query:

| Test | Asserts |
|---|---|
| `test_bronze_names_keep_the_dataset_per_source` | `wallet.accounts` becomes `bronze_wallet.accounts` and `app.events` becomes `bronze_app.events` |
| `test_export_keeps_days_up_to_the_cut`, 3 cases | Each kitchen table keeps only the rows whose local day is on or before the cut, and has no `customer_phone` |
| `test_export_refuses_to_overwrite` | A second export raises `FileExistsError` before any query, and the file is unchanged |
| `test_export_refuses_a_table_that_is_not_in_the_history` | `wallet.accounts` raises `ValueError` before any query |
| `test_export_with_no_rows_up_to_the_cut_writes_nothing` | A cut before the first row raises `ValueError` and leaves the folder empty |
| `test_the_export_command_writes_every_history_table_or_the_one_named` | `main` prints the three paths, or the one path of `--table` |
| `test_history_rows_carry_origin_and_cut` | The load connects as `PLATFORM_LOADER`, appends the three tables with `_ORIGIN` `legacy_export`, the cut date and the source file, and logs them under source `history` |
| `test_a_second_history_load_for_the_same_cut_loads_nothing` | When the log already counts rows for the cut, nothing is appended and the command says so |
| `test_history_orders_have_a_null_phone` | The order rows carry `customer_phone` as null, and the table declares the column |
| `test_history_create_statements_hold_the_exported_columns` | The exported columns plus phone, origin, cut and audit columns equal the columns of each history table |
| `test_all_sources_leave_the_history_out` | `--source all` asks the log only for the last market load and appends nothing when there is nothing else to load |
| `test_a_cut_goes_with_the_history_source_and_only_with_it`, 4 cases | `--cut` with another source, `--source history` without `--cut`, or both days, exit 2 before any connection |

`tests/test_ports.py`, 48 tests on `tools/ports.py`. Each writes small files under `tmp_path`:

| Test | Asserts |
|---|---|
| `test_each_rule_reports_its_violation` | Six bad files: each is reported under its rule, R1, R2, R4 or R5 |
| `test_clean_files_report_nothing` | A staging model that reads a source, a macro call, a YAML type name, a function inside `config()` and the two adapter modules give no problem |
| `test_an_exposure_on_a_silver_model_is_reported` | R3 fires |
| `test_only_the_silver_ref_of_an_exposure_is_reported` | A gold ref beside a silver ref gives one problem, for the silver one |
| `test_an_exposure_reads_the_model_of_a_package_ref_and_refuses_a_source` | A two-argument `ref` is read by its model name, and a `source()` dependency is reported |
| `test_commented_out_sql_reports_nothing` | Line, block and Jinja comments are skipped |
| `test_unnest_and_the_bigquery_type_names_are_reported` | `unnest`, `float64` and `INT64` give three R1 lines |
| `test_the_date_function_says_what_to_use_instead` | The `date(` message names the `local_date` macro and `cast(... as date)` |
| `test_comment_markers_inside_a_string_hide_nothing` | `--` and `/*` inside a quoted string do not hide the code after them |
| `test_a_comment_that_holds_an_apostrophe_is_skipped` | An apostrophe inside a comment does not open a string |
| `test_an_exposure_file_without_dependencies_reports_nothing`, 4 cases | An empty or partial exposure file gives no problem |
| `test_a_dependency_that_is_not_a_string_is_reported` | A number or a mapping in `depends_on` is reported and does not crash the tool |
| `test_every_form_of_ref_names_its_model`, 4 cases | Single quotes, double quotes, a version and a package name all give the model name |
| `test_a_one_to_one_model_may_hold_warehouse_sql_and_read_raw_but_not_the_clock` | The same text gives R5 alone under `dbt/models/one_to_one/`, and R1, R5 and R2 under `dbt/models/gold/` |
| `test_a_client_imported_over_several_lines_is_reported`, 3 cases | `from google.cloud import` with `bigquery` on a later line, in brackets or after a backslash, is R4. The same import of `storage` alone is not |
| `test_a_space_before_the_bracket_hides_no_function` | `dateadd (`, `if (` and `now (` are reported like the forms without a space |
| `test_a_jinja_if_in_brackets_is_no_function` | `{% if (true) %}`, `{%if (true) %}` and `{{ 'a' if (true) else 'b' }}` give no problem |
| `test_a_bracket_in_a_yaml_sentence_is_no_function` | A description with `date (`, `if (` and `now (` gives no problem |
| `test_a_function_in_yaml_is_still_reported` | `if(`, `date(` and `now(` in a `.yml` file are reported |
| `test_more_bigquery_functions_are_reported`, 9 cases | Nine BigQuery functions are R1, and the call with `dbt.` in front of the name is not |
| `test_the_start_time_of_the_dbt_run_is_a_clock` | `run_started_at` is R5 |
| `test_every_clock_function_of_snowflake_is_a_clock`, 8 cases | Each function on Snowflake's page that returns the current date or time is R5 |
| `test_a_dbt_test_may_read_a_source` | A file in `dbt/tests/` that calls `source()` gives no problem |
| `test_the_repo_breaks_no_port_rule` | The checker finds nothing in the tracked files |
| `test_main_returns_1_only_when_there_is_a_problem` | Exit code 1 with a problem, 0 without |

`tests/test_snowflake_setup.py`, 29 tests on `snowflake/setup/`. They read the scripts as text:

| Test | Asserts |
|---|---|
| `test_setup_scripts_are_numbered_in_run_order` | The file numbers are in order and the first five are 01 to 05 |
| `test_every_create_can_run_twice` | Every `create` of a database, a schema or a table has `if not exists`. Any other `create` has `if not exists`, `or replace` or `or alter` |
| `test_no_tracked_file_holds_a_secret` | No tracked file holds a private key header or a quoted password |
| `test_no_script_uses_the_dropped_project_name` | The former project name is in no setup script |
| `test_the_scripts_name_exactly_these_objects` | The upper-case names in the scripts equal a fixed list, and no project object is written in lower case |
| `test_the_scripts_keep_the_cost_settings` | Counted over all scripts: `auto_suspend`, `auto_resume` and `initially_suspended` twice each, one statement timeout of 600 seconds and four of 30, quota 20 twice and quota 5 twice, and two suspend triggers |

The other 23 compare who holds what with fixed lists: the owner of each database, the roles of each user, the grants of the three persona roles
and of the CI and developer roles, and who may attach a policy. `PUBLIC` must receive nothing, no grant may open the query history of others, and
a `grant` or `revoke` the test cannot read fails it. For the MCP server they pin one read-only SQL tool, and the order of the limit on
Cortex: `CORTEX_USER` leaves `PUBLIC` first, then every model is closed, and the agent role is granted last. One test holds the description of the SQL tool to rules 3 and 5 and the warning of rule 10 of
`kb/rules.md`, word for word, one that it names each semantic view and stays under 2,500 characters, and one that each credit monitor sends a notice at 75 percent before it suspends at 100.

`tests/test_governance.py`, 14 tests, cuts the body of each policy out of `07_governance.sql` and runs it in DuckDB, with the name of a role in place
of `current_role()`. It gives each role a phone and the kitchens K01, K03 and `all`, and one role that is on no list, which gets stars and no rows. A
masked phone has to come out unchanged when a view masks it again.

`tests/test_apply_policies.py`, 12 tests, renders `dbt/macros/apply_policies.sql` with Jinja, the real manifest and stand-ins for the warehouse. It
compares the statements for `prod` and `staging` with fixed lists, and expects none on `dev`, `ci` and `structure`. A second run may not add a row
policy that is there, and a table that was replaced gets its policy back. `dbt_project.yml` has to run the macro at the end of a run and keep it out of source freshness.

`tests/test_check_access.py`, 16 tests, gives `tools/check_access.py` answers that break one rule at a time, over SQL and over the MCP server. No phone in
the answer, a savings table the analyst cannot read, an allowlist a role cannot read and an error that is not a refusal never count as a pass. An empty
list of Cortex models gives no problem and no proof (section 4.4). No message prints a phone.

`tests/test_build_semantic.py`, 21 tests, runs `tools/build_semantic.py` on a copy of the KB. The formula of `cancel_rate`, whose numerator is a
difference, is evaluated in DuckDB: 100 orders with 90 completed give 0.1. An atom the view cannot express gives a problem that names it: another
type, a filter on one kitchen, two metrics of one table with different filters, a definition without a full stop, or a metric of an area that has no
view. The view of load health offers the source, the verdict, the two counts and the first day as dimensions, and it joins no kitchen table.

`tests/test_build_glossary.py`, 25 tests, runs `tools/build_glossary.py` on a copy of the KB. A served metric brings its view, its load sources, its synonyms, its definition, its
formula in words and the full text of each gotcha it links, and a metric without `serve` is left out. The rules of `kb/rules.md` are in the text word for
word, a rule that wraps included, under a sentence that says what a reader of the plugin has in place of the gold tables. A link the tool cannot follow is
named, with and without `--check`. `test_an_answer_names_its_tables_and_filters` holds the wording of rule 3 in the KB and in the glossary, and the three
skills that answer with a number and the template of the weekly report must ask for the same six things. Rule 10 must stand in both too, and each of the
four skills and the template must ask for the short and missing days, the warning, the public holiday and the first day of a source.

`tests/test_build_manifest.py`, 17 tests on `tools/build_manifest.py`:

| Test | Asserts |
|---|---|
| `test_the_committed_file_is_what_the_kb_generates` | `kb/manifest.yml` equals a fresh render |
| `test_two_calls_give_the_same_text_wherever_the_kb_stands` | A second render, and one of a copy of the KB in another folder, give the same text |
| `test_every_file_of_an_area_and_the_rules_appear_once` | The entries are the Markdown files under `kb/<area>/` and `kb/rules.md`, each once |
| `test_links_to_and_linked_from_mirror_each_other` | A link from one atom to another stands in both entries |
| `test_a_metric_and_a_table_name_what_they_read_and_what_tests_them` | The model, columns, `served` flag and cases of `orders`, and the load sources of two tables, one of them `none` |
| `test_every_golden_case_is_named_and_a_refusal_stands_at_the_index` | No case is left out, and M01, which the agent must refuse, stands at the index of its area |
| `test_a_new_golden_case_changes_the_metric_and_every_table_it_reads` | A case added to a copy changes the entry of its metric and of both tables in its SQL, and no other |
| `test_a_broken_golden_case_is_left_to_the_eval_round`, 3 cases | An empty file, a case without a rubric and one that names an unknown metric and table do not stop the tool |
| `test_feeds_names_the_generated_files_that_a_change_to_the_atom_moves` | Each atom is edited in a copy of the KB. The semantic views and the glossary that change are the files under `feeds` |
| `test_check_returns_1_on_a_stale_file_and_0_on_a_fresh_one` | `--check` names `make manifest` when a metric lists another column |
| `test_the_gate_round_of_a_changed_input_fails_on_a_stale_manifest`, 4 cases | A metric atom, `kb/rules.md`, the manifest itself and a golden case each put the gate in the plan, and the round then returns 1 and prints rule G29 |
| `test_the_gate_round_prints_a_problem_once_when_two_generated_files_share_it` | An atom that neither the semantic view nor the manifest can use gives one line |

`tests/test_plugin.py`, 32 tests, reads the files of the analyst plugin. No file under `plugin/`, and not the marketplace file, may hold something that
looks like a password, a token, a key or an account name, and a file with each of 24 examples is found. The MCP entry is the address of the
server and nothing else, so it cannot send a credential. The folder holds JSON and Markdown only: no script and no hook. Each skill is under 40 lines,
names the glossary as its only source of definitions, says that the semantic views stand in place of the gold tables and ends with the shape of the reply.

`tests/test_check_semantic.py`, 6 tests, runs `tools/check_semantic.py` with stand-ins for `connect` and `frame`. It pins the five queries, one per view and one per gold table, that
a metric which differs from gold is a problem while the noise of adding floats is not, and that a stale view stops the check before any query.

`tests/test_apply_semantic.py`, 1 test, runs `tools/apply_semantic.py` with stand-ins for `connect` and `scalar`. Each of the two committed files goes to the
warehouse as one statement, with the role `PLATFORM_TRANSFORMER`.

`tests/test_load_health.py`, 7 tests on `agg_load_health_daily`. The SQL of the model and of the warning runs in DuckDB, with stand-ins for the macros:

| Test | Asserts |
|---|---|
| `test_the_unit_tests_of_the_model_hold_in_duckdb`, 4 cases | The rows of each dbt unit test of the model go in and the expected rows come out: 40 percent of the typical count is short and exactly half is ok; a day without rows is missing after the first day and absent before it; two earlier weeks give no typical count and an ok day; an incremental run writes its window and reads the weeks before it |
| `test_the_model_writes_the_sources_and_columns_its_contract_names` | The sources in the SQL are the accepted values of `load_source`, and the columns are those of the contract in their order |
| `test_the_warning_lists_the_days_that_are_not_ok_inside_the_lookback`, 2 cases | `assert_recent_loads_are_complete` has severity `warn` and returns the short and missing days from three days before the as-of to the as-of |

`tests/test_exposures.py`, 4 tests on `dbt/models/gold/_exposures.yml` and `docs/dashboard-spec.md`:

| Test | Asserts |
|---|---|
| `test_the_exposures_are_the_four_readers_of_gold` | The dashboard, the report and the two semantic views, and no other |
| `test_the_exposure_of_the_report_lists_the_tables_it_fetches` | The tables in the queries of `fetch` |
| `test_the_exposure_of_each_semantic_view_lists_the_tables_it_reads` | The gold tables named in the text of the view |
| `test_the_dashboard_spec_reads_the_tables_of_its_exposure_and_names_real_golden_cases` | Each statement parses as Snowflake SQL, the tables are those of the exposure, each case exists, and the first tile holds the statement of its parity row |

`tests/test_erd.py`, 11 tests on `docs/erd.md`. The keys come from the contract files, so no test needs a manifest:

| Test | Asserts |
|---|---|
| `test_the_erd_names_every_gold_model_and_its_keys` | The entities are the gold models, `PK` marks the columns of `meta.grain`, `FK` marks the columns with a `relationships` test, the lines are those tests, every column drawn is in the contract with that type, and each day, kitchen or account column has either a test or a reason on the page |
| `test_an_erd_that_differs_from_a_contract_is_found`, 8 cases | A renamed entity, a missing `PK`, a missing `FK`, an unknown column, a missing line, a line without a test, a missing reason and a reason for a tested column are each reported |
| `test_the_page_gives_the_type_and_the_grain_of_every_gold_model` | The prefix of the name gives fact, dimension or aggregate, and the grain is `meta.grain` |
| `test_a_relationships_test_leaves_the_total_rows_out` | A `relationships` test on a column whose SQL writes `'all'` has the filter `<column> != 'all'`, and no other one has a filter |

`tests/test_ops_sheet_age.py`, 6 tests on two files of `dbt/tests/`. The SQL of the file runs in DuckDB on one row, with a stand-in for the macros:

| Test | Asserts |
|---|---|
| `test_a_month_without_a_target_row_fails_the_build`, 2 cases | On 1 December `assert_open_kitchens_have_a_target` passes with a target for December and names K01 when the newest target is for November |
| `test_a_rating_that_missed_two_weeks_fails_the_build`, 4 cases | With a week that ended on 6 December, `assert_ops_rating_is_recent` passes up to 19 December and fails from 20 December. It also fails for an as-of before that week |

`tests/test_parity_config.py`, 9 tests on `migration/parity.yml` and `migration/inventory.md`. The gold columns come
from the contract files, so no test needs a manifest:

| Test | Asserts |
|---|---|
| `test_every_legacy_table_is_compared_in_both_steps` | There are 7 raw rows, one one-to-one row per legacy table, and each one-to-one model is the left side of a layered row |
| `test_every_known_difference_has_a_reason` | No known difference lacks a reason, and a row without a legacy side holds exactly one |
| `test_every_script_has_a_class_and_a_write_pattern` | Each of the 7 scripts is a job classed `keep`, `merge`, `split` or `retire`, and the write patterns list exactly those scripts |
| `test_every_gold_model_has_a_layered_row` | Each model of a gold contract is the target of a layered row |
| `test_every_gold_column_is_compared_or_explained` | For a gold model with a legacy table, each contract column is compared or is a known difference |
| `test_every_compared_table_but_the_dimension_is_split_by_its_day` | Each one-to-one and layered row with a legacy side has a `day_column`, except the two of `dim_account`. The day and the columns of `split_by` are compared columns of the row |
| `test_no_row_has_its_own_tolerance` | No row holds the key `tolerance` |
| `test_the_serving_rows_cover_what_both_sides_serve` | The names and readers of the serving rows, and `revenue_vs_target` as the only one without a legacy side |
| `test_each_serving_statement_parses_in_its_dialect_and_names_the_as_of` | The left side parses as BigQuery SQL and the right side as Snowflake SQL. A wrong column passes |

`tests/test_one_to_one.py`, 3 tests on the text of `dbt/models/one_to_one/*.sql`. None needs a manifest:

| Test | Asserts |
|---|---|
| `test_every_row_of_the_configuration_has_its_model` | The files are exactly the target models of the one-to-one rows of `migration/parity.yml` |
| `test_each_model_keeps_the_write_pattern_of_its_script` | Each model names the strategy and the unique key of its row under Write patterns in `migration/inventory.md`. A lookback of 3 days is three days back from `as_of()`, and a script without one has no day arithmetic back from a date |
| `test_no_window_counts_from_the_model_itself` | No model holds `{{ this }}`, so a window counts back from the as-of |

`tests/test_parity.py`, 24 tests on `tools/parity.py`. The two warehouses are one DuckDB database behind the `connect` and
`frame` functions of `tools/bq.py` and `tools/sf.py`, so the statements run and no warehouse is reached:

| Test | Asserts |
|---|---|
| `test_checksum_sql_counts_rows_and_keys_and_measures_each_column` | The exact statement for a row that is split by day and kitchen, the `case` that counts a true boolean, and the statement without a `group by` for a table without a day |
| `test_the_raw_layer_counts_the_keys_of_history_and_fivetran_together` | The exact statement over two raw tables |
| `test_a_value_that_differs_is_a_problem`, 5 cases | A row count off by one, a count measured as a sum that is off by 1 in 1,000, a sum off by 0.4 percent, a sum off by 0.001 and a sum missing on one side are problems |
| `test_equal_values_and_the_noise_of_adding_floats_are_not_a_problem`, 3 cases | Equal counts and a value that is null on both sides pass, and so does a sum off by 1e-9, a small sum off by half of 0.0001, and a sum of 10^12 off by 0.5 |
| `test_an_amount_on_another_day_or_in_another_kitchen_is_a_problem`, 2 cases | Two amounts trade places between two days, or between two kitchens on one day. The totals are the same, and each slice is a problem |
| `test_a_slice_on_one_side_only_is_one_problem`, 2 cases | A day and kitchen that only one side holds gives one problem, which names the side |
| `test_a_layer_names_the_latest_day_of_each_side` | `data_through` holds the latest day of each side, and it is null for the raw layer |
| `test_the_lines_of_a_clean_table_do_not_grow_with_its_days` | A table without a difference has two lines, `_rows` and `_slices` |
| `test_problems_are_grouped_by_domain` | A domain without a problem keeps an empty list, and a raw table name with a dot, a problem in a slice and a missing slice find their domain |
| `test_each_layer_reads_its_two_sides` | Raw, one-to-one and serving rows read BigQuery on the left and Snowflake on the right, counts are `int`, sums are `float`, and a row without a legacy table is left out |
| `test_a_layered_row_is_read_on_snowflake_and_nothing_is_read_twice` | Both sides are Snowflake, and the one-to-one checksum already read in the run is reused |
| `test_a_known_difference_keeps_its_line_and_is_not_a_problem` | A flag that differs is a problem until its column is a known difference. Both values stay in the lines |
| `test_a_table_row_without_its_legacy_table_key_is_an_error` | A row that lost the key is not taken for one without a legacy side, neither when it is measured nor when its models are looked up in the manifest |
| `test_a_layer_without_rows_measures_zero_tables` | A layer without a row in the configuration gives zero tables and no error |
| `test_a_number_with_two_readers_is_compared_for_each_and_one_without_a_legacy_side_is_not` | Net revenue on the dashboard differs and the one on the semantic view does not, and both are seen. A row with `legacy_sql: null` is named with its reason |
| `test_the_recheck_compares_the_stored_table_with_its_rerun` | `--recheck` compares `gold` with `recheck` on BigQuery, returns 1 on a difference and writes no file |

`tests/test_migration_gate.py`, 22 tests on `tools/migration_gate.py` and the daily files of `tools/parity.py`. The
fixture `stand_in` replaces `parity.measure` and the manifest, and writes the results under `tmp_path`:

| Test | Asserts |
|---|---|
| `test_a_gate_is_not_measured_while_the_one_below_is_open` | The code is 2 and no file is written while the gate below has no result file or has open lines. A gate with open lines returns 1 |
| `test_a_gate_is_not_measured_while_any_gate_below_is_open` | With `raw` open, an older closed `one_to_one` file does not let `layered` be measured, and the message names `raw` |
| `test_a_model_missing_from_the_manifest_stops_the_run_before_any_query` | The gate and the daily run return 2 and name the model, and nothing is measured |
| `test_a_table_empty_on_both_sides_does_not_close_a_gate`, 2 cases | A raw table with no key and a one-to-one table with no row on either side return 2 and write no file |
| `test_a_served_number_missing_on_both_sides_does_not_close_the_gate` | A serving number that is null on both sides returns 2, and a zero on both sides is a number |
| `test_a_closed_gate_names_the_as_of_the_commit_and_both_values` | The file holds `_meta` and both values of each line, and the last printed line names the as-of and the commit |
| `test_a_gate_with_nothing_to_measure_does_not_close` | Zero tables return 2 and write no file |
| `test_a_daily_file_is_never_overwritten` | A second run is refused, `--rerun` writes `.r1` beside the first file, and the first file is unchanged |
| `test_a_day_that_is_empty_on_both_sides_is_not_measured`, 3 cases | A raw table without a key, a one-to-one table without a row and a served number that is null, each on both sides, return 2 and write no daily file, by the same rule as the gate |
| `test_a_side_that_does_not_end_on_the_as_of_is_not_measured`, 6 cases | When the legacy or the target side ends a day early, ends a day late or holds no data, the gate and the daily run return 2, name the side and write no file. When both sides end on the as-of, the file holds `data_through` |
| `test_a_day_whose_commit_cannot_be_read_leaves_no_file` | A failed commit lookup leaves no file, and the next try measures the day |
| `test_a_daily_file_holds_only_the_layers_whose_gate_is_closed` | With `raw` closed and `one_to_one` open the file holds `raw` alone. With no gate closed the code is 2 and there is no file |
| `test_the_streak_counts_back_and_stops_at_a_problem_or_a_missing_day` | 14 clean files give 14. A problem on the third-last day gives 2 for its domain only, a clean `.r1` gives 14 again, and a missing last day fails the streak |
| `test_a_day_counts_only_when_raw_one_to_one_and_layered_were_compared` | A file with `raw` alone, or without `raw`, does not count. A `serving` entry with a problem ends the streak of its domain |

`tests/test_hash_key.py`, 8 cases that render `dbt/macros/hash_key.sql` with Jinja and stand-ins for dbt's functions:

| Test | Asserts |
|---|---|
| `test_a_salt_that_is_set_goes_into_the_hash` | On `dev` and `prod` the value of `DBT_HASH_SALT` is the salt |
| `test_without_a_salt_dev_uses_the_development_salt` | An unset and an empty variable both give `dev-salt` |
| `test_without_a_salt_the_builds_people_read_stop_when_dbt_executes_and_not_when_it_parses` | An unset and an empty variable both stop `prod` and `staging` with a message that names the variable and the target, and a parse passes |

`tests/test_dedupe.py`, 4 cases that render `dbt/macros/dedupe.sql` and run it in DuckDB:

| Test | Asserts |
|---|---|
| `test_of_two_files_in_one_load_the_later_file_wins`, 2 cases | Two rows of one key with the same load time: the row of the later file is kept, whichever comes first in the table |
| `test_a_later_load_wins_over_a_later_file` | The load time is still the first ordering key |
| `test_every_raw_table_the_macro_reads_in_its_default_order_has_a_source_file` | Each raw table behind a staging model that calls the macro without its own order has the column `_SOURCE_FILE` in `06_raw_tables.sql` |

`tests/test_source_values.py`, 5 cases on `dbt/models/bronze/_bronze__sources.yml`:

| Test | Asserts |
|---|---|
| `test_the_accepted_values_are_the_ones_the_source_writes`, 5 cases | For each status and platform column, the list of the `accepted_values` test equals the set of values the generator writes, so the list cannot fall behind the source or run ahead of it |

`tests/test_persist_docs.py`, 1 test on the manifest:

| Test | Asserts |
|---|---|
| `test_the_descriptions_of_gold_and_of_no_other_layer_reach_the_warehouse` | `persist_docs` is on for relations and columns of exactly the gold models, and each of them has a description for the table and for every column |

### 4.3 Real failures

**T1. The generator stops using the story's seed.** Edit `ingestion/generator.py`:
`np.random.default_rng(story.seed)` becomes `np.random.default_rng()`. Run `python -m pytest tests/test_generator.py -q`.
Two builds no longer agree, here on the row count of one table:

```text
$ python -m pytest tests/test_generator.py -q --tb=line -p no:cacheprovider
E   AssertionError: DataFrame are different
    DataFrame shape mismatch
    [left]:  (625, 5)
    [right]: (619, 5)
FAILED tests/test_generator.py::test_world_is_deterministic - AssertionError:...
1 failed, 11 passed in 6.23s
exit code 1
```

**T2. The late feed is no longer late.** Same file: the delay of `aggregator_b` goes from 1 day to 0. The test
that protects the late-arriving-data story fails:

```text
$ python -m pytest tests/test_generator.py -q --tb=line -p no:cacheprovider
E   AssertionError: assert ({'O00003856', 'O00003863', 'O00003865', 'O00003871', 'O00003878', 'O00003894', ...} and not ({'O00003856', 'O00003863', 'O00003865', 'O00003871', 'O00003878', 'O00003894', ...} & {'O00003853', 'O00003854', 'O00003855', 'O0 [...]
FAILED tests/test_generator.py::test_aggregator_b_deliveries_arrive_the_next_day
1 failed, 11 passed in 6.22s
exit code 1
```

**T3. Someone widens the routing.** Edit `tools/detect.py`: `"kb": {"test", "gate"}` becomes `"kb": {"lint", "test", "gate"}`.
Run `python -m pytest tests/test_ci_tools.py -q`. Two tests notice, the routing test and the report test:

```text
$ python -m pytest tests/test_ci_tools.py -q --tb=line -p no:cacheprovider
E   AssertionError: assert ['lint', 'tes...ound', 'eval'] == ['test', 'gat...ound', 'eval']
E   AssertionError: assert '| lint | - | skipped | not needed by this change |' in '## CI report\n\n1 changed files in 1 units: kb:savings.\n\n| Round | Ran because | Result | Summary |\n|---|---|---|-...wners |\n|---|---|\n| kb:savings | @loctu0402 | [...]
FAILED tests/test_ci_tools.py::test_a_kb_change_skips_the_dbt_rounds - Assert...
FAILED tests/test_ci_tools.py::test_report_shows_each_round_why_it_ran_and_what_stopped
2 failed, 44 passed in 0.80s
exit code 1
```

**T4. The rating window loses a day.** Edit `ingestion/sources.py:141`: `timedelta(days=28)` becomes
`timedelta(days=27)`. Run `python -m pytest tests/test_sources_files.py -q`. Delivery A, on the first day of the
window, drops out, so one delivery is left with rating 5:

```text
$ python -m pytest tests/test_sources_files.py -q --tb=line -p no:cacheprovider
E   assert (np.int64(1), np.float64(5.0)) == (2, 4.5)
FAILED tests/test_sources_files.py::test_rating_averages_the_28_days_before_each_sunday
1 failed, 5 passed in 3.24s
exit code 1
```

Three more edits to the same function fail the same test, each with its own numbers:

| Edit | The test reads | Why |
|---|---|---|
| `timedelta(days=29)` | `(3, 3.33)` | Delivery C, one day before the window, comes in |
| `(day <= sunday)` becomes `(day < sunday)` | `(1, 4.0)` | Delivery B, on the Sunday that ends the window, drops out |
| `local_day(rated["delivered_at"])` becomes `rated["delivered_at"].dt.date` | `(1, 5.0)` | 00:30 local on 2 November is 17:30 on 1 November in UTC, so A drops out |

The first version of this test, on commit `bd8126c`, had A on 10 November and C on 30 October, both at noon. With
27 days and with 29 days it still printed `6 passed`. A review and a run on a scratch clone found that on
2026-12-26, and commit `26ebd45` moved the three deliveries onto the edges.

**T5. Every run rewrites every partition.** Edit `ingestion/sources.py:112`: the condition becomes `if False:`. The
second write of the same frames reports 8 partitions instead of 0:

```text
$ python -m pytest tests/test_sources_files.py -q --tb=line -p no:cacheprovider
E   AssertionError: assert 8 == 0
FAILED tests/test_sources_files.py::test_unchanged_partitions_are_not_rewritten
1 failed, 5 passed in 2.58s
exit code 1
```

The same edit on `write_tab`, at `ingestion/sources.py:149`, fails the tab test, now named `test_a_tab_is_written_once`,
with `assert (True is True and True is False)`.

**T6. The sample partitions are not cut.** Edit `ingestion/generate.py:70`: the frames go to `write_files` without
`.groupby(...).head(200)`. This test needs no database, so the laptop shows it:

```text
$ python -m pytest tests/test_generate.py -q --tb=line -p no:cacheprovider
E   assert 215980 < 200000
FAILED tests/test_generate.py::test_samples_hold_every_source_and_stay_small
1 failed, 7 skipped in 2.99s
exit code 1
```

**T7. The frontier is written before the sinks.** Edit `ingestion/generate.py`: `write_frontier(conn, as_of)` and
`conn.commit()` move above `write_files`. On the laptop nothing fails, because the seven tests that would notice
skip without Postgres:

```text
$ python -m pytest tests/test_generate.py -q --tb=line -p no:cacheprovider
1 passed, 7 skipped in 6.72s
exit code 0
```

The same edit with a stand-in for Postgres, a dictionary in memory loaded as a pytest plugin from a
scratch folder (not in the repo, not what CI runs):

```text
$ python -m pytest tests/test_generate.py -q --tb=line -p no:cacheprovider -p fakepg
E   assert datetime.date(2026, 12, 2) == datetime.date(2026, 12, 1)
FAILED tests/test_generate.py::test_a_failing_sink_leaves_the_frontier_where_it_was
1 failed, 7 passed in 6.77s
exit code 1
```

Four more edits, each run both ways on 2026-12-26. Without Postgres each printed `1 passed, 7 skipped`. On the
stand-in:

| Edit in `generate.py` | Test that fails | It prints |
|---|---|---|
| `if frontier and as_of < frontier:` becomes `if False:` | `test_an_older_as_of_than_the_frontier_is_refused` | `Failed: DID NOT RAISE AsOfError` |
| the partial day keeps every order, not those before the cut | `test_a_partial_day_writes_only_orders_before_the_hour` | `assert (574 > 0 and np.False_)` |
| the partial day also writes the frontier | `test_a_partial_day_writes_only_orders_before_the_hour` | `assert datetime.date(2026, 12, 2) == datetime.date(2026, 12, 1)` |
| the partial day skips the check of the day before | `test_a_partial_day_needs_the_day_before` | `Failed: DID NOT RAISE AsOfError` |

The stand-in proves the logic of `generate.py` and the assertions. It says nothing about the SQL, the transaction or
the types Postgres returns. The run that counts is CI, on `postgres:16`.

**T8. The sample files stop joining, or a phone can be dialled again.** Five edits on 2026-12-26, on a clone of
`e21ce25`, each run alone. None needs Postgres. The first one, with the `where` lines left out:

```text
$ python -m pytest tests/test_generate.py::test_samples_hold_every_source_and_stay_small -q -W error
E       assert (200 == 200 and 200 > 0 and np.False_)
1 failed in 6.27s
exit code 1
```

The three parts are the rows of `orders.csv`, the rows of `deliveries.csv`, and whether every delivery found its
order. The last one is false.

| Edit | Test | It prints |
|---|---|---|
| `deliveries.csv` takes every delivery of the two days, not those of the sampled orders (`generate.py:63`) | `test_samples_hold_every_source_and_stay_small` | `assert (200 == 200 and 200 > 0 and np.False_)`, exit 1 |
| orders are not cut to 200 before the join (`generate.py:58`) | same test | `assert (200 == 200 and 200 > 0 and np.False_)`, exit 1 |
| the csv loop does not cut (`generate.py:69`) | same test | `1 passed`, exit 0 |
| neither of the two cuts is kept | same test | `assert (1228 == 200)`, exit 1 |
| the phone prefix goes back to `09` (`generator.py:160`) | `test_orders_carry_a_fake_phone_that_repeats` | `AssertionError: assert (np.False_)`, exit 1 |

**T9. The fetcher is broken five ways.** Each row is one edit in `ingestion/fetch_market.py`, the test run with
`python -m pytest tests/test_fetch.py -q -k <test>`, then the edit undone:

| Edit | Test | It prints |
|---|---|---|
| the unfinished-day rule compares with `>` instead of `>=` (`:55`) | `test_today_in_the_business_time_zone_has_not_finished` | `1 failed, 10 deselected` |
| the same rule takes the date in UTC | same test | `1 failed, 10 deselected` |
| a `break` after `failed = True`, so the loop stops at the first failure | `test_one_failing_feed_does_not_stop_the_others` | `1 failed, 10 deselected` |
| the snapshot is read before `--refetch` is looked at (`:60`) | `test_a_refetch_gets_past_a_snapshot_that_cannot_be_read` | `1 failed, 10 deselected` |
| `weather_rows` swaps the highest and lowest temperature | `test_each_feed_parses_its_captured_answer` | `1 failed, 1 passed, 9 deselected` |

The first four edits passed the tests as first written. The failing-feed test asked for the broken feed last, the
date rule was tested only with the year 2999, and the captured answers were checked for their keys alone. A task
review found the first, and the other tests were tightened in the same round.

By hand on 27 December 2026 at 10:30 local time, before the rule existed:

```text
$ python ingestion/fetch_market.py --feed weather --as-of 2026-12-27 --root <folder>
weather: wrote <folder>/weather/as_of=2026-12-27.json
```

The file held `temp_max_c: 32.0` for a day with more than thirteen hours left. The same command now prints:

```text
fetch_market.py: error: 2026-12-27 has not finished, and a snapshot is kept once
exit code 2
```

**T10. The history export, the file reader and the as-of flag are broken seven ways.** One edit at a time on
2026-12-28, each undone after its run. The first two rows were run with
`python -m pytest tests/test_history.py tests/test_sources_files.py -q`, the others with
`python -m pytest tests/test_eval_golden.py -q`:

| Edit | Test that sees it | The laptop prints |
|---|---|---|
| `bronze_name` returns `bronze.<table>` (`migration/export_history.py:24`) | `test_bronze_names_keep_the_dataset_per_source` and the export tests | `6 failed, 13 passed, 5 errors` |
| the message for an empty folder is removed (`ingestion/sources.py:128-129`) | `test_a_table_with_no_partition_is_named_with_its_folder` | `1 failed, 23 passed` |
| rule E15 is removed (`tools/eval_golden.py:78-80`) | `test_a_case_reading_the_clock_is_reported` | `4 failed, 16 passed` |
| the rule reads lower case only (`:73`) | same test, the upper-case case | `1 failed, 19 passed` |
| `render` leaves `{as_of}` unfilled (`:144`) | `test_render_fills_the_as_of_date`, `test_a_case_whose_two_answers_differ_fails_the_live_run` | `2 failed, 18 passed` |
| `--live` no longer asks for `--as-of` (`:338-339`) | `test_live_without_an_as_of_is_refused` | `1 failed, 19 passed` |
| `--as-of` is no longer read as a date (`:334`) | `test_a_mistyped_as_of_is_refused` | `1 failed, 19 passed` |

**T11. The as-of dates are broken six ways.** One edit at a time on 2026-12-28, each undone after its run, with
`python -m pytest tests/test_platform_dates.py tests/test_ci_tools.py -q`, 40 tests:

| Edit | Tests that see it | The laptop prints |
|---|---|---|
| the as-of is the run's own day (`airflow/dags/platform_dates.py:12`) | the first three date tests | `3 failed, 37 passed` |
| the as-of is read in UTC (`:12`) | `test_a_utc_logical_date_still_maps_to_the_local_day` | `1 failed, 39 passed` |
| `logical_dates` starts one day early (`:16`) | `test_logical_dates_invert_as_of`, `test_the_command_line_prints_one_logical_date_per_line` | `2 failed, 38 passed` |
| a run with no logical date is not refused (`:10-11`) | `test_a_run_without_a_logical_date_has_no_as_of` | `1 failed, 39 passed` |
| a backwards range is accepted (`:24-25`) | `test_a_range_that_runs_backwards_is_refused` | `1 failed, 39 passed` |
| an `airflow` change leaves out the test round (`tools/detect.py:15`), run again on 2026-12-28 with `tests/test_ci_tools.py` alone | `test_a_change_to_the_image_or_its_stack_runs_lint_test_and_the_image_check`, 2 of its cases | `2 failed, 53 passed` |

By hand on 2026-12-27:

```text
$ python airflow/dags/platform_dates.py 2026-12-30 2027-01-01
2026-12-31T00:30:00+07:00
2027-01-01T00:30:00+07:00
2027-01-02T00:30:00+07:00
$ python airflow/dags/platform_dates.py 2027-01-01 2026-12-30
usage: platform_dates.py [-h] FIRST LAST
platform_dates.py: error: FIRST is after LAST
```

The run that fires on 2027-01-01 at 00:30 in Vietnam has as-of 2026-12-31. Under a data-interval timetable the same
run would carry a logical date one day earlier and an as-of of 2026-12-30. Over 730 consecutive days,
`logical_dates` followed by `as_of_for` gave back every day.

**T12. Six edits to the parity configuration and the inventory.** One edit at a time on 2026-12-28, each
undone after its run, with `python -m pytest tests/test_parity_config.py -q`:

| Edit | Tests that see it | The laptop prints |
|---|---|---|
| the reason of `customer_phone` is removed (`migration/parity.yml`) | `test_every_known_difference_has_a_reason`, naming the column | `1 failed, 4 passed` |
| `rating` leaves the layered row of `fct_orders` | `test_every_gold_column_is_compared_or_explained`, naming `('fct_orders', 'rating')` | `1 failed, 4 passed` |
| the write pattern of `fct_orders.sql` is deleted (`migration/inventory.md`) | `test_every_script_has_a_class_and_a_write_pattern`, naming the script | `1 failed, 4 passed` |
| the one-to-one row of `fct_orders` is deleted | `test_every_legacy_table_is_compared_in_both_steps` | `1 failed, 4 passed` |
| the layered row of `fct_orders` is deleted | `test_every_gold_model_has_a_layered_row` and two others | `3 failed, 2 passed` |
| a layered row with `legacy_table: null` and no known difference is added | `test_every_known_difference_has_a_reason`, naming the model | `1 failed, 4 passed` |

**T13. The gate skips the ones below, and the comparison accepts half a percent.** The first edit on 2026-12-28, the second on 2026-12-30, each undone after
its run. First, `why_not(args.gate)` becomes `None` at `tools/migration_gate.py:25`, so a gate no longer looks at the ones below or
at the manifest:

```text
$ python -m pytest tests/test_parity.py tests/test_migration_gate.py -q --tb=line -p no:cacheprovider
E   AssertionError: assert (0 == 2)
     +  where 0 = run_gate('layered')
gate layered: 7 tables, 0 open lines, closed for 2026-12-01 on abc1234
E   AssertionError: assert 0 == 2
     +  where 0 = run_gate('layered')
gate layered: 7 tables, 0 open lines, closed for 2026-12-01 on abc1234
E   Failed: a query was sent
FAILED tests/test_migration_gate.py::test_a_gate_is_not_measured_while_the_one_below_is_open
FAILED tests/test_migration_gate.py::test_a_gate_is_not_measured_while_any_gate_below_is_open
FAILED tests/test_migration_gate.py::test_a_model_missing_from_the_manifest_stops_the_run_before_any_query
3 failed, 17 passed in 1.09s
exit code 1
```

Second, two values are equal again when they differ by up to 0.5 percent (`FLOAT_NOISE` becomes `{"rel_tol": 0.005}` at `tools/parity.py:22`):

```text
$ python -m pytest tests/test_parity.py tests/test_migration_gate.py -q --tb=line -p no:cacheprovider
E   AssertionError: assert [] == ['m.orders: 1...ainst 1001.0']
E   AssertionError: assert [] == ['m.net_amoun...ainst 1004.0']
E   AssertionError: assert [] == ['m.net_amoun...nst 1000.001']
FAILED tests/test_parity.py::test_a_value_that_differs_is_a_problem[orders-1000.0-1001.0]
FAILED tests/test_parity.py::test_a_value_that_differs_is_a_problem[net_amount-1000.0-1004.0]
FAILED tests/test_parity.py::test_a_value_that_differs_is_a_problem[net_amount-1000.0-1000.001]
3 failed, 41 passed in 2.56s
exit code 1
```

More edits, one at a time, same command. The three with 27 tests ran on 2026-12-29 and the five with 44 on 2026-12-30:

| Edit | Test that sees it | The laptop prints |
|---|---|---|
| known differences count as problems (`tools/parity.py:177`) | `test_a_known_difference_keeps_its_line_and_is_not_a_problem` | `1 failed, 19 passed` |
| a gate with zero tables closes (`tools/migration_gate.py:30`) | `test_a_gate_with_nothing_to_measure_does_not_close` | `1 failed, 19 passed` |
| a gate looks only one gate down (`tools/migration_gate.py:10`) | `test_a_gate_is_not_measured_while_any_gate_below_is_open` | `1 failed, 19 passed` |
| a table that is empty on both sides is accepted (`tools/migration_gate.py:33`) | both cases of `test_a_table_empty_on_both_sides_does_not_close_a_gate` | `2 failed, 18 passed` |
| the gate does not look for its models in the manifest (`tools/migration_gate.py:16`) | `test_a_model_missing_from_the_manifest_stops_the_run_before_any_query` | `1 failed, 19 passed` |
| the daily run does not look for its models in the manifest (`tools/parity.py:243`) | the same test | `1 failed, 19 passed` |
| an open gate is measured in the daily file (`tools/parity.py:233`) | `test_a_daily_file_holds_only_the_layers_whose_gate_is_closed` | `1 failed, 19 passed` |
| a second run without `--rerun` is accepted (`tools/parity.py:239`) | `test_a_daily_file_is_never_overwritten` | `1 failed, 19 passed` |
| the streak reads the first file of a day (`tools/parity.py:269`) | `test_the_streak_counts_back_and_stops_at_a_problem_or_a_missing_day` and one other | `2 failed, 18 passed` |
| a day counts whichever layers its file holds (`tools/parity.py:273`) | `test_a_day_counts_only_when_raw_one_to_one_and_layered_were_compared` | `1 failed, 19 passed` |
| a day that is empty on both sides is written (`tools/parity.py:250`) | `test_a_day_that_is_empty_on_both_sides_is_not_measured` | `3 failed, 24 passed` |
| the commit is looked up after the file is opened (`tools/parity.py:257`) | `test_a_day_whose_commit_cannot_be_read_leaves_no_file` | `1 failed, 26 passed` |
| a row without the key `legacy_table` is left out of the manifest check (`tools/parity.py:93`) | `test_a_table_row_without_its_legacy_table_key_is_an_error` | `1 failed, 26 passed` |
| `compare` returns `problems[1:]` (`tools/parity.py:147`) | `test_a_value_that_differs_is_a_problem` and five others | `12 failed, 32 passed` |
| the statement has no `group by` (`tools/parity.py:44`) | `test_checksum_sql_counts_rows_and_keys_and_measures_each_column`. In eight others DuckDB refuses the statement: `column "order_date" must appear in the GROUP BY clause` | `11 failed, 33 passed` |
| `split_by` is ignored (`tools/parity.py:35`) | `test_an_amount_on_another_day_or_in_another_kitchen_is_a_problem` and seven others | `10 failed, 34 passed` |
| a day the tables do not end on is written (`tools/parity.py:253`) | `test_a_side_that_does_not_end_on_the_as_of_is_not_measured` | `6 failed, 38 passed` |
| a gate the tables do not end on is written (`tools/migration_gate.py:37`) | the same test | `6 failed, 38 passed` |

**T14. The agent stage is broken 43 ways.** One edit at a time in `tools/eval_golden.py` on 2026-12-28, the four with 175 tests on 2026-12-29, each undone after its run, with
`python -m pytest tests/test_eval_golden.py -q`, 122 tests then and 123 for the edit of the first word. Rows 25 to 28 also ran
`tests/test_ports.py`, 185 tests together. Rows 29 to 34 ran on 150 tests, after the gate began to refuse quotes and time travel, and the last five on 159:

| Edit | Test that sees it | The laptop prints |
|---|---|---|
| the write words are not looked for (`:22`) | `test_a_reply_that_is_more_than_one_read_statement_is_invalid` | `2 failed, 120 passed` |
| any first word is accepted (`:199`) | `test_a_reply_that_is_more_than_one_read_statement_is_invalid` | `1 failed, 122 passed` |
| the gate on gold is off (`:199`) | `test_a_statement_that_reads_beyond_gold_is_invalid` | `21 failed, 101 passed` |
| the words of `NOT_GOLD` are not looked for (`:176`) | `test_a_statement_that_reads_beyond_gold_is_invalid` | `7 failed, 115 passed` |
| the clock is not looked for (`:176`) | `test_a_statement_that_reads_beyond_gold_is_invalid` | `2 failed, 120 passed` |
| the tables are not looked at (`:189`) | `test_a_statement_that_reads_beyond_gold_is_invalid` | `5 failed, 117 passed` |
| a function with a schema is accepted (`:187`) | `test_a_statement_that_reads_beyond_gold_is_invalid` | `2 failed, 120 passed` |
| a statement the parser cannot read is accepted (`:179`) | `test_a_statement_that_reads_beyond_gold_is_invalid` | `1 failed, 121 passed` |
| a `with` name is not known (`:189`) | `test_the_gate_takes_every_expected_statement` and `test_a_statement_that_ends_in_a_semicolon_is_still_one_statement` | `2 failed, 120 passed` |
| the floor of the tolerance is 0.005 (`:139`) | `test_answers_are_equal_within_half_a_percent_or_one_step_of_four_decimals` | `2 failed, 120 passed` |
| a date or a list is compared as a number (`:142`) | `test_answers_are_equal_within_half_a_percent_or_one_step_of_four_decimals` and `test_an_answer_of_another_type_or_shape_is_a_miss_with_its_link` | `4 failed, 118 passed` |
| an invalid reply is run (`:224`) | `test_only_the_sql_of_an_answerable_case_reaches_the_warehouse` | `1 failed, 121 passed` |
| the user's own role is used (`:395`) | `test_the_agent_runs_as_the_analyst_with_a_timeout_and_keeps_every_reply` | `1 failed, 121 passed` |
| the timeout is not set (`:397`) | `test_the_agent_runs_as_the_analyst_with_a_timeout_and_keeps_every_reply` | `1 failed, 121 passed` |
| the prompt opens a golden case (`:164`) | `test_the_prompt_reads_the_kb_of_its_area_in_order_and_nothing_else` | `3 failed, 119 passed` |
| one failed case stops the run (`:238`) | `test_a_query_that_fails_on_the_warehouse_is_an_error_for_that_case_only` and two others | `4 failed, 118 passed` |
| the judge is asked about a wrong table (`:254`) | `test_a_miss_on_the_wrong_table_is_not_judged_and_a_failed_judge_leaves_the_miss` | `1 failed, 121 passed` |
| the judge hides the cap (`:257`) | `test_a_cap_reached_before_the_judge_stops_the_run_and_keeps_the_miss` | `1 failed, 121 passed` |
| the cap is not checked (`:271`) | `test_the_run_stops_when_its_tokens_pass_the_cap_and_asks_every_area_first` and the test above | `2 failed, 120 passed` |
| cached tokens are not counted (`:276`) | `test_the_run_stops_when_its_tokens_pass_the_cap_and_asks_every_area_first` and two others | `3 failed, 119 passed` |
| the KB text is not cached (`:285`) | `test_the_kb_text_is_the_cached_block_of_every_question` | `1 failed, 121 passed` |
| the areas are asked one after the other (`:317`) | `test_the_run_stops_when_its_tokens_pass_the_cap_and_asks_every_area_first` and the test of the cap before the judge | `2 failed, 120 passed` |
| a cap that is not a number is accepted (`:389`) | `test_a_cap_that_is_not_a_number_opens_nothing` | `1 failed, 121 passed` |
| a reply the model did not finish is read (`:278`) | `test_a_run_in_which_every_reply_is_cut_off_exits_with_1` | `1 failed, 121 passed` |
| the kind of a source is not looked at (`:182`) | `test_a_statement_that_reads_beyond_gold_is_invalid` | `6 failed, 179 passed` |
| only a function is refused as a source, not a semantic view (`:182`) | `test_a_statement_that_reads_beyond_gold_is_invalid` | `1 failed, 184 passed` |
| the word `sqlfluff` is accepted (`:23`) | `test_a_statement_that_reads_beyond_gold_is_invalid`, the directive in the middle and at the end | `2 failed, 183 passed` |
| a parser failure is reported as a model failure (`:222`) | `test_a_reply_that_cannot_be_read_is_not_blamed_on_the_model_call` | `1 failed, 184 passed` |
| a double quote is accepted (`:23`) | `test_a_statement_that_reads_beyond_gold_is_invalid` | `3 failed, 147 passed` |
| a dollar sign is accepted (`:23`) | `test_a_statement_that_reads_beyond_gold_is_invalid` | `3 failed, 147 passed` |
| the stand-in name is accepted (`:23`) | `test_a_statement_that_reads_beyond_gold_is_invalid` | `1 failed, 149 passed` |
| `setvariable` is accepted (`:23`) | `test_a_statement_that_reads_beyond_gold_is_invalid` | `2 failed, 148 passed` |
| `at` and `before` are accepted (`:23`) | `test_a_statement_that_reads_beyond_gold_is_invalid` | `2 failed, 148 passed` |
| the name of a function is not compared with the clock functions (`:187`) | `test_a_statement_that_reads_beyond_gold_is_invalid` | `3 failed, 147 passed` |
| `--agent` takes `dev` (`:365`) | `test_the_agent_stage_on_dev_is_refused_before_any_connection` | `1 failed, 158 passed` |
| the run goes on after a missing privilege (`:249`) | `test_a_statement_refused_for_a_missing_privilege_stops_the_run` | `6 failed, 153 passed` |
| a table the model made up counts as a missing privilege (`:246`) | `test_a_name_the_model_made_up_does_not_stop_the_run` | `1 failed, 158 passed` |
| the comment markers are accepted (`:22`) | `test_a_statement_that_reads_beyond_gold_is_invalid` | `5 failed, 170 passed` |
| only `Object` is read as a refused name (`:241`) | `test_a_name_the_model_made_up_does_not_stop_the_run` | `3 failed, 172 passed` |
| a name without a schema counts as a gold model (`:246`) | `test_a_name_the_model_made_up_does_not_stop_the_run` | `1 failed, 174 passed` |
| only a missing privilege stops the run (`:249`) | `test_a_warehouse_that_refuses_every_statement_stops_the_run` | `4 failed, 171 passed` |
| a failed model call counts as a missing privilege (`:240`) | `test_a_model_call_that_is_not_authorized_is_an_error_of_that_call` | `1 failed, 158 passed` |
| a run that stopped early exits with 0 (`:344`) | `test_a_statement_refused_for_a_missing_privilege_stops_the_run` and the two tests of the cap | `8 failed, 151 passed` |

The check for `->>` has no test that only it passes or fails: SQLFluff 4.5.0 cannot read a chain either, so the parser refuses it too.

**T15. The access rules and the semantic view are broken nine ways.** One edit at a time on 2026-12-28, each undone after its run:

| Edit | What the test sees | Failed |
|---|---|---|
| the row policy uses `exists` and compares `kitchen_id` with itself | the partner reads K01, K03 and `all` | 1 |
| `PLATFORM_CI` leaves the mask's list | the role that builds staging reads stars, and would write them | 1 |
| staging may hash without a salt | no error on `staging` | 2 |
| the macro adds a row policy that is there already | three statements in place of one | 1 |
| `grant usage on database RAW to role PLATFORM_ANALYST with grant option` | a grant the test cannot read | 10 |
| the MCP server gets a second tool | two tools, and a name that is not on the list | 2 |
| `CORTEX_MODELS_ALLOWLIST` is set to `'All'` | the limit is not in the script | 1 |
| the numerator of a ratio has no brackets | 99.1 in place of 0.1 | 3 |
| the analyst does not read savings first | a missing table passes as a refusal | 3 |

**T16. The migrations of the source are broken nine ways.** One edit at a time on 2027-01-02, each undone after its run, with
`python -m pytest tests/test_source_migrations.py tests/test_schema_notice.py -q`. First, a new migration adds `tip_amount` to `kitchen.orders` and the
dbt sources do not declare it:

```text
$ python -m pytest tests/test_source_migrations.py tests/test_schema_notice.py -q --tb=line -p no:cacheprovider
E   AssertionError: assert (['RAW.KITCHE...eclared'], []) == ([], [])
FAILED tests/test_schema_notice.py::test_every_column_of_the_raw_tables_is_declared
1 failed, 21 passed, 2 skipped in 1.52s
exit code 1
```

Without `--tb=line` the message holds the sentence `RAW.KITCHEN.ORDERS has a new column TIP_AMOUNT; staging ignores it until it is declared`. Second, a new migration drops the column `discount`:

```text
$ python -m pytest tests/test_source_migrations.py tests/test_schema_notice.py -q --tb=line -p no:cacheprovider
E   AssertionError: 20270103000000_no_discount.sql drops a table or a column; Fivetran, the loaders and the staging models read columns by name and the one-time history tables cannot follow, so add a column instead
FAILED tests/test_source_migrations.py::test_no_migration_breaks_a_reader_of_the_source
1 failed, 21 passed, 2 skipped in 0.53s
exit code 1
```

| Edit | Test that sees it | The laptop prints |
|---|---|---|
| a migration is named `20270103_order_tip.sql` | `test_every_file_is_a_migration_with_a_timestamp_of_its_own` | `1 failed, 21 passed, 2 skipped` |
| a second migration has the timestamp `20270102000100` | the same test | `1 failed, 21 passed, 2 skipped` |
| one of the three patterns is not looked for: drop, rename or type | `test_a_statement_that_breaks_a_reader_is_refused` | `3 failed`, `2 failed` and `2 failed` |
| comments are read as statements | `test_a_statement_that_keeps_every_reader_working_is_accepted` | `1 failed, 21 passed, 2 skipped` |
| `alter table` is not read for new columns | `test_a_column_that_a_later_migration_adds_is_read` | `1 failed, 21 passed, 2 skipped` |

On the stand-in for Postgres of T7, a `run` that creates the tables again fails `test_a_source_without_its_tables_stops_the_run_with_the_error_of_the_database`
with `Failed: DID NOT RAISE UndefinedTable`. Neither of the two tests that compare columns on Postgres has been seen failing, because the stand-in holds no columns.

**T17. The check of the live source database is broken seven ways.** One edit at a time on 2027-01-02, each undone after its run. The first five ran
`python -m pytest tests/test_source_schema.py -q --tb=no -p no:cacheprovider`. With the line that compares two types removed from `differences`:

```text
$ python -m pytest tests/test_source_schema.py -q --tb=no -p no:cacheprovider
FAILED tests/test_source_schema.py::test_a_fact_is_missing_extra_or_different
1 failed, 4 passed, 9 skipped in 3.02s
exit code 1
```

| Edit | Test that sees it | The laptop prints |
|---|---|---|
| a constraint stays in the type that is read from a file | `test_the_migrations_give_each_column_its_type_and_each_table_its_protection` and `test_a_column_that_a_later_migration_adds_has_its_type` | `2 failed, 3 passed, 9 skipped` |
| the policies are not read from the files | `test_the_migrations_give_each_column_its_type_and_each_table_its_protection` | `1 failed, 4 passed, 9 skipped` |
| a difference returns 0 | `test_a_difference_fails_the_step_and_is_printed` | `1 failed, 4 passed, 9 skipped` |
| the connection is not set read-only | `test_a_database_that_matches_passes_and_is_read_on_a_read_only_connection` | `1 failed, 4 passed, 9 skipped` |
| `source_schema` is not soft, so it stops the generator | `test_the_day_simulator_checks_the_structure_first_and_writes_whatever_the_check_says` | `1 failed, 3 passed, 28 deselected` with `tests/test_dags.py -k simulator` |
| the Dockerfile does not copy `supabase/migrations` | `test_the_image_holds_every_file_the_deploy_runs_in_it` | `1 failed, 40 deselected` with `tests/test_ops_scripts.py -k image_holds` |

Before the alert page named the new step, `test_the_alert_page_names_every_step` failed with `Extra items in the left set: 'source_schema'`. The nine tests
on Postgres have not been seen failing on the laptop, which has none. They ran first in CI.

**T18. An operations page quotes code that is not there.** On 2027-01-02, with `python -m pytest tests/test_operations_pages.py -q --tb=no -p no:cacheprovider`. The quoted
line of `open_ops_book` with `open_by_url` in place of `open_by_key` fails `test_every_line_of_code_a_page_quotes_is_in_the_file_it_names`, and the row of the Google Cloud
page without its link fails `test_every_page_is_in_the_index`. Each prints `1 failed, 1 passed` and exits with 1.

**T19. The demand patterns are flattened four ways.** One edit at a time in `ingestion/generator.py` on 2027-01-02, each undone after its run, with
`python -m pytest tests/test_generator.py::<test> -q -p no:cacheprovider`. Every run prints `1 failed` and exits with 1.

| Edit | Test that fails |
|---|---|
| every value of `DEMAND_LEVEL` is 1.0 | `test_each_kitchen_has_its_own_demand_level` |
| the brand shares are not rotated by kitchen | `test_each_kitchen_leads_with_a_different_brand` |
| the growth runs from 1.0 to 1.0 | `test_orders_grow_over_the_story` |
| a holiday multiplies by 1.0 | `test_a_holiday_lifts_orders` |

**T20. The reading of the typed targets is broken eight ways.** One edit at a time on 2027-01-02, each undone after its run, with
`python -m pytest tests/test_ops_targets_as_typed.py::<test> -q --tb=no -p no:cacheprovider`. Every run prints `1 failed` and exits with 1.

| Edit | Test that fails |
|---|---|
| staging keeps the separators of the net revenue | `test_staging_reads_the_typed_tab_back_as_the_targets_it_was_typed_from` |
| staging does not turn day, month, year around | same test |
| staging keeps the blank row | same test |
| staging takes the platform as typed | same test |
| staging does not drop the row entered twice | same test |
| `as_typed` writes the exponent with one decimal, which loses digits | same test |
| staging uses `cast` for the orders, not `try_cast` | `test_a_cell_that_holds_no_number_or_date_is_left_empty` |
| `as_typed` returns the clean cells | `test_the_tab_holds_each_fault_a_hand_typed_sheet_has` |

**T21. The new columns of the date dimension are broken three ways.** One edit at a time in `dim_date.sql` on 2027-01-02, each undone after its run, with
`python -m pytest tests/test_dim_date.py -q --tb=no -p no:cacheprovider`. A week that starts on Sunday and a quarter cut to the year each print
`1 failed, 2 passed`. Paydays cut to days 1 and 15 print `2 failed, 1 passed`. Every run exits with 1.

### 4.4 What test does not prove

- A skipped test is not a failed test. 22 tests skip when `PLATFORM_TEST_PG_DSN` is unset. 199 more skip when
  `dbt/target/manifest.json` is missing: all 178 in `test_eval_golden.py`, 9 in `test_apply_policies.py`, 8 in `test_kb_gates.py`, 2 in `test_schema_notice.py`, 1 in
  `test_ci_tools.py` and 1 in `test_persist_docs.py`. CI runs `make parse` first and has the service, so all 87 ran on `e21ce25`. Nothing checks that the skip count
  is zero, and the report shows only the last line of pytest.
- No test calls a provider or a real sheet. The two captured answers prove the parsers against what the providers
  sent on one day. A changed answer format, a provider that is down and a real Google Sheet are met only by a run by
  hand.
- The tests that need Postgres run on Postgres 16 in a container, not on a Supabase project. That run is done by hand, with
  `PLATFORM_TEST_PG_DSN` set to a test project.
- The rule on migrations finds the statements that drop, rename or change a type by their words. It is not a SQL parser, so a statement built inside a `do`
  block can pass it. The reviewer of the pull request reads the file.
- The Supabase integration is not connected, so no migration has been applied by it.
- The file tests write to a local folder. No test opens a `gs://` URL and none calls `open_ops_book`, because both
  need a real credential. Their first real run is the first day on real services.
- Event timestamps written to the second instead of the microsecond (`date_unit="us"` becomes `"s"` at
  `ingestion/sources.py:117`) printed `6 passed` when it was tried, with the six tests the file had then: every event time in the story is a
  whole second.
- Only the unchanged partition is pinned. No test changes a partition and checks that it is written again.
- `read_files` names the table and the folder only when it reads a whole table and finds no partition. Asked
  for a list of days, it still fails inside pandas when one of them has no file.
- Eight of the nine tests of `generate.py` skip without Postgres. A laptop run of a broken `generate.py` prints
  `1 passed, 8 skipped` and exits 0 (failure T7 and the four edits under it). Read the `passed` count of the CI run.
- A rerun that reads nothing: with `after = frontier` in `run`, a rerun of the same day takes an empty window, and all
  nine tests still pass on the stand-in. The rule that a rerun reads the last day again has no test.
- The 200-row cut inside the csv loop: without `.head(200)` at `ingestion/generate.py:69` the samples test still
  passes, because orders are already cut at line 58 and nothing asserts the row count of the other csv files. What is
  pinned: `orders.csv` at exactly 200 rows, its join with `deliveries.csv` (failure T8), and the cut of the partitions
  (failure T6).
- `main`, `--until` and `--dry-run` have no test. They were run by hand with the database calls faked.
- The 26 dbt unit tests, eight on the kitchen models, one on `stg_ops__monthly_targets`, seven on the savings models, four on `agg_demand_factors_daily`, four on
  `agg_load_health_daily` and two on `dim_date`, have not run in dbt, because they need a warehouse. `dbt parse` accepts them, but it does not compare their inputs with the sources the model reads.
  Those of `agg_load_health_daily` run on DuckDB in `tests/test_load_health.py`, those of `dim_date` in `tests/test_dim_date.py`, and the staging model of the targets runs on DuckDB in `tests/test_ops_targets_as_typed.py`, which does not prove that Snowflake gives the same rows.
- Nothing added for the move to Snowflake has run on Snowflake or BigQuery. The stand-ins pin the columns, the
  statements and their order, not the warehouse's behaviour: types on load, privileges of the loader role, time zones.
  The setup scripts are read as text and no statement in them is executed, except the bodies of the two policies, which run in DuckDB. The export query runs on DuckDB, so
  BigQuery has never run it.
- No test proves that Snowflake hides a phone or a row. The tests prove what the two expressions return for a role and which statements
  the macro sends. `tools/check_access.py` checks the rules listed in `docs/architecture.md` on the account, by hand after a build, and it has not run yet.
- No test proves that the plugin installs, that a person can sign in through it or that an assistant follows a skill. The tests read its files. The
  pattern for an account name finds an address, an assignment, a name right after the word "account" and the short form such as two letters and five digits.
  It does not find an `organization-account` anywhere else in a sentence, because that has the shape of an ordinary word such as `week-on-week`.
- No test runs the queries in the skills. Snowflake's page does not say whether the view returns a calendar day without orders, so the query for the last
  day keeps only days with orders. The first run on an account shows whether it holds.
- No parser has read the files of `snowflake/semantic/` or `snowflake/setup/`. A syntax error in a view is met when `tools/apply_semantic.py` runs, and one in the setup scripts when the owner pastes them.
- Snowflake does not document the argument and the answer of the SQL tool of an MCP server. `tools/check_access.py` takes the one argument the
  server lists and the first list of rows in the answer, and stops when it finds neither.
- Snowflake's page says that access to models covers the one that runs an agent. It does not say that the SQL tool works with every model closed. That
  is not confirmed until `tools/check_access.py --via mcp` has run on an account. No check starts an agent.
- `show cortex base models` returns only the models a role was granted, so an empty list looks the same for a closed limit and for a list that cannot
  be read. `tools/check_access.py` therefore reports a model it finds, and takes its proof from the parameter `CORTEX_MODELS_ALLOWLIST`. The parameter
  is one of two ways to a model. The owner looks at the other, the grant of `CORTEX-MODEL-ROLE-ALL`, by hand.
- No test calls Fivetran. `ingestion/fivetran.py` leaves a running sync alone and takes its end as the sync of the night, although that sync may have
  started before the last orders of the day were written. The freshness check does not see such a gap.
- `tools/schema_notice.py` has not read a real `information_schema`. The view shows only the tables the role may read, so a table without a grant
  looks like a table that is gone. A type that changed is not seen, because only names are compared.
- `tools/source_schema.py` has not read the source project: its tests run on the Postgres 16 of CI. It reads `information_schema.columns`, which shows only the
  tables the role may read, and gives a length or a precision for `numeric` only. It compares columns, types, row level security and the
  names of policies. Keys, defaults, `not null`, grants and the text of a policy are not compared, so a policy rewritten under its own name passes. A statement in a
  form the reader does not know is found by `test_the_structure_read_from_the_migrations_is_the_one_postgres_creates`, not before.
- No test runs `ops/maintenance/dump_metadata.sh` or the commands of the maintenance DAG. Lint reads the script with `bash -n`. The first night on the machine
  shows whether a container gets the token of the machine, whether the upload is allowed and whether `airflow db clean` reaches the database.
- `tools/clone_test.py` has not run on Snowflake. The test compares its three statements as text.
- No test imports the six DAG files, `airflow/dags/platform_common.py` or `airflow/plugins/failure_alert.py`, because Airflow is not installed beside the tests. Lint compiles
  them, which finds a syntax error and not a wrong argument. The job `dag_check` imports them (section 14). No alert has been sent to Slack or by email. The Airflow commands in `docs/alerts.md` have not run either.
- The one-to-one models are read as text and no test runs their SQL. The one-to-one gate is where a wrong value is seen.
- The parity statements run on DuckDB in the tests. Neither BigQuery nor Snowflake has run one, and no gate has been measured.
  The statements of the serving rows and of `docs/dashboard-spec.md` are only parsed. The first run on both services shows whether they work and agree.
- A result file names the last commit when `PLATFORM_COMMIT` is not set, even if the working tree has edits that are not
  committed. `count_true` counts the true values, so a null on one side and a false on the other look equal.
- Parity compares sums and counts, not rows. In `fct_orders` two orders of one kitchen on one day can trade values and
  nothing is seen. In a table split by day alone, two rows of one day can. `dim_account` has no day, so it is one total and two
  accounts can trade balances. The raw layer counts keys and compares no value. A served rate, such as the on-time rate, may differ by 0.0001.
- The one-to-one and layered layers are compared as whole tables, and a run is refused when the latest day of a side is not the
  as-of. That day is the latest over all tables of the layer. One table that stops early on one side shows as missing days. One that
  stops early on both sides is not seen. The raw layer has no day, so nothing ties its count to the as-of.
- The first live run of the parity tools has to check five things: that `concat` accepts one argument on both engines,
  for a table with a one-column key; that a date cast to string reads `YYYY-MM-DD` on both; that a `timestamp_tz` cast to string gives as many distinct values as the BigQuery
  text of the same instants; that the float sums of `prep_minutes` and `delivery_minutes` agree to 0.0001 for each kitchen and day; and
  whether Fivetran's tables keep soft-deleted rows, which `keys_sql` would count.
- The first one-to-one parity run has to look at `prep_minutes` and `delivery_minutes`. Minutes are whole seconds divided
  by 60, so a duration whose seconds leave remainder 3 when divided by 6 is a tie at one decimal: 69 seconds is 1.15. The
  two engines may round a tie differently, so the run compares both columns per order on such durations. A tie that
  rounds differently is fixed in the one-to-one model. A known difference on the column would hide every other
  difference in it.
- The first Fivetran sync has to show two things: that `ordered_at`, `picked_up_at` and `delivered_at` land as
  `TIMESTAMP_TZ` with offset 0, and that `_fivetran_deleted` is never null, because a null there drops the row.
- `snowflake/setup/06_raw_tables.sql` names the database `RAW`, while the loader reads `RAW_DATABASE`
  (`ingestion/load_raw.py:43`). No test or script creates the tables under another database name.

### 4.5 The port rules checker

`tools/ports.py` checks five rules that keep warehouse-specific code behind the adapters. The rules are stated in
`docs/architecture.md`. It reads the tracked and untracked `.py` files and every file under `dbt/models/` and
`dbt/tests/`.

| Rule | Reports | Code |
|---|---|---|
| R1 | A listed warehouse-only function outside `config()`, or a cast to `float64` or `int64` | `tools/ports.py:62-66` |
| R2 | A model whose name does not start with `stg_` that calls `source()` | `tools/ports.py:69-71` |
| R3 | A dependency in `dbt/models/gold/_exposures.yml` that is not a gold model | `tools/ports.py:72-79` |
| R4 | A Python file other than `tools/sf.py` and `tools/bq.py` that imports the Snowflake or BigQuery client | `tools/ports.py:53-55` |
| R5 | A clock function, or dbt's `run_started_at`, under `dbt/models/` or `dbt/tests/` | `tools/ports.py:67-68` |

R1 and R2 skip `dbt/models/one_to_one/` (`tools/ports.py:9`). Those models hold warehouse SQL and read raw on purpose, and
the exemption leaves with the folder at the cutover. R5 still applies there. R2 leaves `dbt/tests/` alone, because three tests need the
source itself. Two compare the raw keys with staging to find a lost row, and `assert_file_loads_have_no_gap` compares the load log with
the calendar.

An `if` inside a Jinja block is not reported, because Jinja has its own `if`. So a SQL `if(` in a string inside such a block passes. In a
`.yml` file `date`, `if` and `now` count only when the bracket follows at once, because a description may hold `local date (Asia/Ho_Chi_Minh)`.

One line per rule. R1 and R4 are lines of `python tools/ports.py` on branch `seam`:

```text
  - dbt/models/gold/ops/agg_kitchen_daily.sql: R1 warehouse-only function countif; use sum(case when ...) or a project macro
  - report/daily_report.py: R4 imports a warehouse client; move the warehouse calls into tools/sf.py or tools/bq.py
```

No file of the branch breaks R2, R3 or R5. For these, one edit was made, the command was run and the edit was
removed. R5 and R2 come from a new file `dbt/models/gold/ops/fct_probe.sql` that holds
`select current_date as d from {{ source('kitchen', 'orders') }}`. R3 comes from `ref('stg_kitchen__orders')` added to
`depends_on` in the exposure file:

```text
  - dbt/models/gold/ops/fct_probe.sql: R5 reads the clock with current_date; take the date from as_of()
  - dbt/models/gold/ops/fct_probe.sql: R2 calls source() outside a staging model; read the stg_ model with ref()
  - dbt/models/gold/_exposures.yml: R3 exposure depends on stg_kitchen__orders, which is not a gold model; point it at a gold model
```

Without the exemption the seven one-to-one models add 20 lines. For this run `ONE_TO_ONE` at `tools/ports.py:9` was set
to a folder that does not exist, and the edit was undone after it:

```text
$ python -m pytest tests/test_one_to_one.py tests/test_ports.py -q --tb=line -p no:cacheprovider
E   AssertionError: assert ['dbt/models/...l with ref()'] == ['dbt/models/...l with ref()']
      At index 0 diff: 'dbt/models/one_to_one/one_to_one__n.sql: R1 warehouse-only function dateadd; use dbt.dateadd or a project macro' != 'dbt/models/one_to_one/one_to_one__n.sql: R5 reads the clock with current_date; take the date from as_of()'
FAILED tests/test_ports.py::test_a_one_to_one_model_may_hold_warehouse_sql_and_read_raw_but_not_the_clock
1 failed, 23 passed in 0.93s
exit code 1

$ python tools/ports.py
  - dbt/models/one_to_one/one_to_one__fct_orders.sql: R1 warehouse-only function datediff; use dbt.datediff or a project macro
  - dbt/models/one_to_one/one_to_one__fct_savings_daily.sql: R2 calls source() outside a staging model; read the stg_ model with ref()
[...]
ports: 84 files checked; 40 problems
exit code 1
```

It has no CI job of its own. The lint round runs it on the files it lints (section 3.6), and `test_the_repo_breaks_no_port_rule`
runs it on every tracked file. By hand on this branch:

```text
$ python tools/ports.py
ports: 162 files checked; 0 problems
exit code 0
```

It does not prove that the SQL runs on either warehouse. R1 knows only the function and type names listed at
`tools/ports.py:11-36`, so any other dialect construct passes. `dbt/macros/` is not read by R1 or R5, and the SQL of
`kb/` and `evals/golden/` is not read at all.

## 5. gate: is the knowledge base well-formed, and does every gold model keep its contract?

- **Runs for units:** dbt, kb, `kb:<area>`, `golden:<area>`, ci.
- **Command:** `python tools/gate.py --plan plan.json` (`ci.yml:124`), after `make parse`.
- **Code:** `tools/gate.py`, 210 lines, helpers in `tools/kb.py`. Rules G27, G28 and G29 are in `tools/generated.py`, with the text of each file from `tools/build_semantic.py`, `tools/build_glossary.py` and `tools/build_manifest.py`.
- **Scope from the plan** (`tools/gate.py:175-189`): contract rules run when a dbt or ci unit changed. Area rules
  run for the plan's KB areas. The term rule and the links of `kb/rules.md` run whenever any area is in scope.
  The changelog rule of section 5.6 runs only when the plan was made from a git diff. Rules G27, G28 and G29 run in every
  gate round. After a change to a golden case alone, the last line says `nothing in scope` and those three have still run.
- **Baseline today:**

```text
$ python tools/gate.py
gate: contracts of 11 gold models; KB data_health, kitchen_ops, market, savings with 13 metrics, 11 tables and 10 gotchas; 0 problems
exit code 0
```

What it reads. A KB file is called an atom: YAML frontmatter the tools read, then a body a person reads. This is
`kb/savings/metrics/balance.md`, cut after the Source contract section:

```markdown
---
metric: balance
area: savings
label: Savings balance
synonyms: [aum, savings balance, assets under management]
model: fct_savings_daily
type: snapshot
numerator: aum_end
denominator: null
filters: []
columns: [date_day, aum_end]
grain: date_day
period: read the last day of the period
unit: currency
---

# Savings balance

## Definition
The savings balance is the sum of every account's end-of-day balance, interest included. [...]

## Formula
The numerator is `aum_end` on one day. There is no denominator.

## Source contract
| Column | Role |
|---|---|
| date_day | period |
| aum_end | numerator |
```

The dbt side comes from `dbt/target/manifest.json`, read by `models()` in `tools/kb.py:95-105`: for each model its
schema, whether the contract is enforced, and each column's `data_type`.

### 5.1 Contract rules

```python
# tools/gate.py:16-31
def contract_problems(models_, areas):
    gold = {n: m for n, m in models_.items() if m["schema"] == "gold"}
    documented = {t: a.name for a in areas for t in a.tables}
    problems = []
    for name, m in sorted(gold.items()):
        if not m["enforced"]:
            problems.append(f"gold model {name} does not enforce its contract")
        untyped = sorted(c for c, t in m["columns"].items() if not t)
        if untyped:
            problems.append(f"gold model {name} has columns without a data_type: {untyped}")
        if name not in documented:
            problems.append(f"gold model {name} has no table atom under kb/")
    for name, area in sorted(documented.items()):
        if name not in gold:
            problems.append(f"kb/{area}/tables/{name}.md documents {name}, which is not a gold model")
    return problems
```

**G1. A gold model enforces its contract** (`tools/gate.py:21`). With `enforced: true`, dbt refuses to build the
table when its columns or types differ from the YAML. Break it: in `dbt/models/gold/savings/_savings__models.yml`,
set `contract: {enforced: false}`, then `dbt parse`.

```text
$ python tools/gate.py
- gold model fct_savings_daily does not enforce its contract
gate: contracts of 6 gold models; KB kitchen_ops, savings with 10 metrics, 6 tables and 7 gotchas; 1 problems
exit code 1
```

**G2. Every contract column has a type** (`tools/gate.py:23`). Break it: same file,
`{name: cash_in_amount, data_type: numeric}` becomes `{name: cash_in_amount}`, then `dbt parse`.

```text
$ python tools/gate.py
- gold model fct_savings_daily has columns without a data_type: ['cash_in_amount']
gate: contracts of 6 gold models; KB kitchen_ops, savings with 10 metrics, 6 tables and 7 gotchas; 1 problems
exit code 1
```

**G3. Every gold model has a table atom** (`tools/gate.py:26`). Break it: delete
`kb/savings/tables/fct_savings_daily.md`. One deletion trips nine messages, because four metrics, two gotchas, the
index and the changelog all point at that file:

```text
$ python tools/gate.py
- gold model fct_savings_daily has no table atom under kb/
- kb/savings/metrics/account_churn.md reads fct_savings_daily, which has no table atom in kb/savings/tables
- kb/savings/metrics/balance.md reads fct_savings_daily, which has no table atom in kb/savings/tables
- kb/savings/metrics/funded_accounts.md reads fct_savings_daily, which has no table atom in kb/savings/tables
- kb/savings/metrics/net_flow.md reads fct_savings_daily, which has no table atom in kb/savings/tables
- kb/savings/gotchas/interest-moves-balance-not-flow.md applies to ['fct_savings_daily'], which kb/savings does not define
- kb/savings/gotchas/snapshots-read-the-last-day.md applies to ['fct_savings_daily'], which kb/savings does not define
- kb/savings/index.md links to tables/fct_savings_daily.md, which does not exist
- kb/savings/changelog.md links to tables/fct_savings_daily.md, which does not exist
gate: contracts of 6 gold models; KB kitchen_ops, savings with 10 metrics, 5 tables and 7 gotchas; 9 problems
exit code 1
```

**G22. A table atom documents a gold model** (`tools/gate.py:29`). Break it: copy that atom to
`kb/savings/tables/fct_revenue_daily.md`. Rules G8 and G15 fire too:

```text
$ python tools/gate.py
- kb/savings/tables/fct_revenue_daily.md documents fct_revenue_daily, which is not a gold model
- kb/savings/tables/fct_revenue_daily.md names itself fct_savings_daily, but the file is fct_revenue_daily.md
- kb/savings/tables/fct_revenue_daily.md is not linked from kb/savings/index.md
gate: contracts of 6 gold models; KB kitchen_ops, savings with 10 metrics, 7 tables and 7 gotchas; 3 problems
exit code 1
```

### 5.2 Shape rules: each atom against its template

Each atom is compared with `kb/_template/<kind>.md`, for the kinds index, metric, table and gotcha.

```python
# tools/gate.py:34-52
def shape_problems(atom, kind, area, key):
    template = read_atom(TEMPLATES / f"{kind}.md")
    problems = []
    missing, extra = sorted(set(template.meta) - set(atom.meta) - {"serve"}), sorted(set(atom.meta) - set(template.meta))
    if missing or extra:
        problems.append(f"{atom.rel} frontmatter differs from kb/_template/{kind}.md: missing {missing}, extra {extra}")
    if atom.sections() != template.sections():
        problems.append(f"{atom.rel} has sections {atom.sections()}, kb/_template/{kind}.md has {template.sections()}")
    empty = [s for s in template.sections() if s in atom.sections() and not atom.section(s)]
    if empty:
        problems.append(f"{atom.rel} leaves sections empty: {empty}")
    if atom.meta.get("area") != area:
        problems.append(f"{atom.rel} says area {atom.meta.get('area')}, but it lives in kb/{area}")
    if key and atom.meta.get(key) != atom.name:
        problems.append(f"{atom.rel} names itself {atom.meta.get(key)}, but the file is {atom.name}.md")
    found = PLACEHOLDER.search(CODE.sub("", atom.body) + " ".join(str(v) for v in atom.meta.values()))
    if found:
        problems.append(f"{atom.rel} still holds a template placeholder: {found.group()}")
    return problems
```

**G4. Same frontmatter keys as the template** (`:37`). `serve` is the one key a metric may leave out. A table atom needs `load_sources`, and rule R8 of section 6 reads its value. Break it: remove `unit: currency` from `balance.md`.

```text
$ python tools/gate.py
- kb/savings/metrics/balance.md frontmatter differs from kb/_template/metric.md: missing ['unit'], extra []
gate: contracts of 6 gold models; KB kitchen_ops, savings with 10 metrics, 6 tables and 7 gotchas; 1 problems
exit code 1
```

**G5. Same sections in the same order** (`:40`). Break it: rename `## Example` to `## Sample`.

```text
$ python tools/gate.py
- kb/savings/metrics/balance.md has sections ['Definition', 'Formula', 'Grain and period', 'Source contract', 'Gotchas', 'Sample'], kb/_template/metric.md has ['Definition', 'Formula', 'Grain and period', 'Source contract', 'Gotchas', 'Example']
gate: contracts of 6 gold models; KB kitchen_ops, savings with 10 metrics, 6 tables and 7 gotchas; 1 problems
exit code 1
```

**G6. No empty section** (`:42`). Break it: delete the text under `## Formula`.

```text
$ python tools/gate.py
- kb/savings/metrics/balance.md leaves sections empty: ['Formula']
gate: contracts of 6 gold models; KB kitchen_ops, savings with 10 metrics, 6 tables and 7 gotchas; 1 problems
exit code 1
```

**G7. The area in the file is its folder** (`:45`). Break it: `area: savings` becomes `area: kitchen_ops`.

```text
$ python tools/gate.py
- kb/savings/metrics/balance.md says area kitchen_ops, but it lives in kb/savings
gate: contracts of 6 gold models; KB kitchen_ops, savings with 10 metrics, 6 tables and 7 gotchas; 1 problems
exit code 1
```

**G8. The name in the file is the file name** (`:47`). Break it: `metric: balance` becomes `metric: aum`.

```text
$ python tools/gate.py
- kb/savings/metrics/balance.md names itself aum, but the file is balance.md
gate: contracts of 6 gold models; KB kitchen_ops, savings with 10 metrics, 6 tables and 7 gotchas; 1 problems
exit code 1
```

**G9. No template placeholder is left** (`:49`). A placeholder is any `<text>` outside code, by the pattern
`<[A-Za-z][^<>\n]*>` in `tools/kb.py:17`. Break it: start the definition with `<FILL the definition>`.

```text
$ python tools/gate.py
- kb/savings/metrics/balance.md still holds a template placeholder: <FILL the definition>
gate: contracts of 6 gold models; KB kitchen_ops, savings with 10 metrics, 6 tables and 7 gotchas; 1 problems
exit code 1
```

### 5.3 Metric rules

```python
# tools/gate.py:55-76
def metric_problems(area):
    problems = []
    for m in area.metrics.values():
        kind, denominator = m.meta.get("type"), m.meta.get("denominator")
        if kind not in TYPES:
            problems.append(f"{m.rel} has type {kind}, not one of {sorted(TYPES)}")
        if (kind == "ratio") != (denominator is not None):
            problems.append(f"{m.rel} must have a denominator if and only if its type is ratio")
        if m.meta.get("serve", "semantic") != "semantic":
            problems.append(f"{m.rel} has serve: {m.meta['serve']}, and the only value is semantic")
        if m.meta.get("model") not in area.tables:
            problems.append(f"{m.rel} reads {m.meta.get('model')}, which has no table atom in kb/{area.name}/tables")
        columns = set(m.meta.get("columns") or [])
        used = column_refs(m.meta.get("numerator")) | column_refs(denominator)
        for predicate in m.meta.get("filters") or []:
            used |= column_refs(predicate)
        if used - columns:
            problems.append(f"{m.rel} formula reads {sorted(used - columns)}, which its columns list leaves out")
        listed = {row[0] for row in table_rows(m.section("Source contract"))}
        if listed != columns:
            problems.append(f"{m.rel} Source contract lists {sorted(listed)}, the frontmatter lists {sorted(columns)}")
    return problems
```

**G10. The type is additive, snapshot or ratio** (`:59`). The type tells a reader how to roll the metric up over
time: add the days, read the last day, or divide two sums. Break it: `type: snapshot` becomes `type: gauge`.

```text
$ python tools/gate.py
- kb/savings/metrics/balance.md has type gauge, not one of ['additive', 'ratio', 'snapshot']
gate: contracts of 6 gold models; KB kitchen_ops, savings with 10 metrics, 6 tables and 7 gotchas; 1 problems
exit code 1
```

**G11. A ratio has a denominator, and only a ratio has one** (`:61`). A ratio stored as one number cannot be
re-aggregated, so numerator and denominator stay apart. Break it: in `deposit_conversion.md`, `denominator: null`.

```text
$ python tools/gate.py
- kb/savings/metrics/deposit_conversion.md must have a denominator if and only if its type is ratio
gate: contracts of 6 gold models; KB kitchen_ops, savings with 10 metrics, 6 tables and 7 gotchas; 1 problems
exit code 1
```

**A metric's model has a table atom in the same area** (`:65`). Shown inside the G3 output above.

**`serve` is `semantic` or is left out** (`:63`). `semantic` puts the metric in the generated semantic view and in the glossary of the plugin.
`test_a_metric_may_leave_serve_out_and_may_not_give_it_another_value` breaks it.

**G12. The formula reads only columns the metric declares** (`:67-72`). `column_refs` (`tools/kb.py:90-92`) pulls
the identifiers out of numerator, denominator and filters, leaving out function names, SQL keywords and quoted
strings. Break it: in `net_flow.md`, `numerator: sum(cash_in_amount)`.

```text
$ python tools/gate.py
- kb/savings/metrics/net_flow.md formula reads ['cash_in_amount'], which its columns list leaves out
gate: contracts of 6 gold models; KB kitchen_ops, savings with 10 metrics, 6 tables and 7 gotchas; 1 problems
exit code 1
```

**G13. The Source contract table equals the frontmatter list** (`:73-75`). The table is what a person reads, the
list is what the tools read. Break it: add a row `| cash_in_amount | numerator |` to the table in `balance.md`.

```text
$ python tools/gate.py
- kb/savings/metrics/balance.md Source contract lists ['aum_end', 'cash_in_amount', 'date_day'], the frontmatter lists ['aum_end', 'date_day']
gate: contracts of 6 gold models; KB kitchen_ops, savings with 10 metrics, 6 tables and 7 gotchas; 1 problems
exit code 1
```

### 5.4 Area rules

```python
# tools/gate.py:93-127
def area_problems(area, owner_rules):
    if not area.index or not area.changelog:
        return [f"kb/{area.name} needs index.md and changelog.md, copied from kb/_template"]
    problems = shape_problems(area.index, "index", area.name, None)
    for kind, atoms in (("metric", area.metrics), ("table", area.tables), ("gotcha", area.gotchas)):
        for atom in atoms.values():
            problems += shape_problems(atom, kind, area.name, kind)
    if not area.tables:
        problems.append(f"kb/{area.name} needs at least one table atom")
    problems += metric_problems(area)
    for g in area.gotchas.values():
        unknown = sorted(set(g.meta.get("applies_to") or []) - set(area.metrics) - set(area.tables))
        if unknown:
            problems.append(f"{g.rel} applies to {unknown}, which kb/{area.name} does not define")
    entries = re.split(r"^## ", area.changelog.body, flags=re.M)[1:]
    if not entries:
        problems.append(f"{area.changelog.rel} has no entry")
    for entry in entries:
        if "**Type:**" not in entry or "**Affects:**" not in entry:
            problems.append(f"{area.changelog.rel} entry '{entry.splitlines()[0]}' misses its Type or Affects line")
    found = PLACEHOLDER.search(CODE.sub("", area.changelog.body))
    if found:
        problems.append(f"{area.changelog.rel} still holds a template placeholder: {found.group()}")
    for atom in area.atoms():
        problems += link_problems(atom) + dialect_problems(atom)
    linked = {(area.index.path.parent / t).resolve() for t in LINK.findall(area.index.body)}
    for atom in area.atoms()[1:]:
        if atom.path.resolve() not in linked:
            problems.append(f"{atom.rel} is not linked from {area.index.rel}")
    lines = [owners for pattern, owners in owner_rules if pattern == f"/kb/{area.name}/"]
    if not lines:
        problems.append(f".github/CODEOWNERS has no line for /kb/{area.name}/")
    elif sorted(area.index.meta.get("owners") or []) != sorted(lines[-1]):
        problems.append(f"{area.index.rel} names owners {area.index.meta.get('owners')}, CODEOWNERS names {lines[-1]}")
    return problems
```

**G21. An area has `index.md` and `changelog.md`** (`:94`). Break it: delete `kb/savings/changelog.md`.

```text
$ python tools/gate.py
- kb/savings needs index.md and changelog.md, copied from kb/_template
gate: contracts of 6 gold models; KB kitchen_ops, savings with 10 metrics, 6 tables and 7 gotchas; 1 problems
exit code 1
```

**An area has at least one table** (`:100`). `test_gate_catches_an_area_without_a_table` breaks it. An area may have no
metric since 2026-12-28, because the market area certifies none: its orders are synthetic and its prices are real.

**G16. A gotcha applies to names the area defines** (`:103-106`). Break it: in
`gotchas/snapshots-read-the-last-day.md`, `applies_to: [balance, lifetime_value]`.

```text
$ python tools/gate.py
- kb/savings/gotchas/snapshots-read-the-last-day.md applies to ['lifetime_value'], which kb/savings does not define
gate: contracts of 6 gold models; KB kitchen_ops, savings with 10 metrics, 6 tables and 7 gotchas; 1 problems
exit code 1
```

**G23. The changelog has an entry** (`:107-109`). An entry is a `## ` heading. Break it: turn every `## ` into `### `.

```text
$ python tools/gate.py
- kb/savings/changelog.md has no entry
gate: contracts of 6 gold models; KB kitchen_ops, savings with 10 metrics, 6 tables and 7 gotchas; 1 problems
exit code 1
```

**G17. Each entry has a Type and an Affects line** (`:110-112`). Break it: write `Type:` without the bold marks.

```text
$ python tools/gate.py
- kb/savings/changelog.md entry 'Interest rate cut, 20 October 2026' misses its Type or Affects line
gate: contracts of 6 gold models; KB kitchen_ops, savings with 10 metrics, 6 tables and 7 gotchas; 1 problems
exit code 1
```

**G25. The changelog holds no template placeholder** (`:113-115`). An entry copied from the template, or from the
message of rule G24, still has its `<...>` marks until someone fills it in. Break it: paste the entry G24 prints
(section 5.6) at the end of `kb/savings/changelog.md`, as printed.

```text
$ python tools/gate.py --plan plan.json
- kb/savings/changelog.md still holds a template placeholder: <what changed>
gate: contracts of 6 gold models; KB savings with 6 metrics, 4 tables and 4 gotchas; changelog entries for 1 changed gold models; 1 problems
exit code 1
```

**G26. The SQL of an atom holds no BigQuery form** (`:87-90`). The rule reads the code of every atom, of the changelog and of
`kb/rules.md`, and the numerator, denominator and filters of a metric, with the pattern lint uses for the golden cases (L8). An agent
copies this SQL, so a form Snowflake refuses would fail in its hands. It does not read `kb/_template/`. Break it: in the example of
`kitchen_ops/metrics/delivery_time.md`, write `safe_divide(sum(delivery_minutes_sum), sum(completed_orders))`.

```text
$ python tools/gate.py
- kb/kitchen_ops/metrics/delivery_time.md holds BigQuery SQL: safe_divide(
gate: contracts of 11 gold models; KB data_health, kitchen_ops, market, savings with 13 metrics, 11 tables and 10 gotchas; 1 problems
exit code 1
```

**G14. A relative link points at a file that exists** (`tools/gate.py:79-84`). Break it: in `balance.md`, link to
`../gotchas/nope.md`.

```text
$ python tools/gate.py
- kb/savings/metrics/balance.md links to ../gotchas/nope.md, which does not exist
gate: contracts of 6 gold models; KB kitchen_ops, savings with 10 metrics, 6 tables and 7 gotchas; 1 problems
exit code 1
```

**G15. The index links every atom** (`:118-121`). An atom the index does not link is one a reader, or an agent
that starts from the index, never finds. Break it: in `index.md`, point the net flow link at `balance.md`.

```text
$ python tools/gate.py
- kb/savings/metrics/net_flow.md is not linked from kb/savings/index.md
gate: contracts of 6 gold models; KB kitchen_ops, savings with 10 metrics, 6 tables and 7 gotchas; 1 problems
exit code 1
```

**G19. CODEOWNERS has a line for the area** (`:122-124`). Break it: remove the `/kb/savings/` line.

```text
$ python tools/gate.py
- .github/CODEOWNERS has no line for /kb/savings/
gate: contracts of 6 gold models; KB kitchen_ops, savings with 10 metrics, 6 tables and 7 gotchas; 1 problems
exit code 1
```

**G18. The index names the same owners as CODEOWNERS** (`:125`). Break it: `owners: ["@someone-else"]` in
`index.md`.

```text
$ python tools/gate.py
- kb/savings/index.md names owners ['@someone-else'], CODEOWNERS names ['@loctu0402']
gate: contracts of 6 gold models; KB kitchen_ops, savings with 10 metrics, 6 tables and 7 gotchas; 1 problems
exit code 1
```

### 5.5 Term rule: one term, one metric

```python
# tools/gate.py:130-139
def term_problems(areas):
    seen, problems = {}, []
    for area in areas:
        for m in area.metrics.values():
            terms = {m.name, str(m.meta.get("label")), *map(str, m.meta.get("synonyms") or [])}
            for term in sorted({t.lower().replace("_", " ") for t in terms}):
                owner = f"{area.name}/{m.name}"
                if seen.setdefault(term, owner) != owner:
                    problems.append(f"'{term}' names both {seen[term]} and {owner}, so a question cannot route to one metric")
    return problems
```

**G20.** A question reaches a metric through its name, label or a synonym. A term two metrics claim has no single
answer. Break it: add `net inflow` to the synonyms of `kitchen_ops/orders`, a term `savings/net_flow` already owns.

```text
$ python tools/gate.py
- 'net inflow' names both kitchen_ops/orders and savings/net_flow, so a question cannot route to one metric
gate: contracts of 6 gold models; KB kitchen_ops, savings with 10 metrics, 6 tables and 7 gotchas; 1 problems
exit code 1
```

### 5.6 Changelog rule: a changed model owes an entry for every gold table it reaches

Every other gate rule reads the repo as it stands. This one reads what a pull request changed.

The case it is for: SQL changes what a gold column means, and the column keeps its name and its type. The contract
still holds, the ground round still finds every column, and the offline eval never looks at data. The knowledge
base goes on describing the old meaning, and nothing is red. The SQL that changed may be the gold model's own, or
that of a silver model two steps upstream. No tool can tell a change of meaning from a refactor, so the rule asks
for something a tool can check: whoever changes the SQL of a model writes one changelog entry in the same pull
request, names every gold table the change reaches, and says which numbers moved.

It has two halves. `detect` writes two fields into `plan.json`. `new_changelog_entries` holds the headings the
pull request adds to each `kb/<area>/changelog.md`. `model_reach` holds, for each changed `.sql` file under
`dbt/models/` and each seed, the models that file reaches in the manifest, a model itself included. A macro and `dbt_project.yml`, which
holds `on_time_minutes`, count as reaching every gold table with a table atom, because nothing traces which model uses them:

```python
# tools/detect.py:84-99, stored in the plan at :142
def model_reach(paths, manifest):
    every = sorted(table for area in area_names() for table in load_area(area).tables)
    reach = {}
    for path in paths:
        is_model = path.startswith("dbt/models/") and path.endswith(".sql")
        if path == "dbt/dbt_project.yml" or (path.startswith("dbt/macros/") and path.endswith(".sql")):
            reach[path] = every
        elif is_model or (path.startswith("dbt/seeds/") and path.endswith(".csv")):
            impact = dbt_impact([path], manifest) if manifest else None
            if impact:
                reach[path] = impact[1]
            elif is_model:
                reach[path] = [Path(path).stem]
            else:
                reach[path] = [] if manifest else every
    return reach


# tools/detect.py:149-156, called from main at :191
def new_changelog_entries(diff_lines):
    entries, area = {}, None
    for line in diff_lines:
        if line.startswith("+++ "):
            area = line.split("/")[2] if line.startswith("+++ b/kb/") else None
        elif area and line.startswith("+## "):
            entries.setdefault(area, []).append(line[4:].strip())
    return entries
```

`gate` then works area by area. A table atom of the area is owed an entry when some changed file reaches its
model. The entry counts when its heading is new and its Affects line links that table atom:

```python
# tools/gate.py:142-167, called from main at :188-189
def owed_entries(reach, area):
    owed = {table: sorted(path for path, reached in reach.items() if table in reached) for table in area.tables}
    return {table: paths for table, paths in owed.items() if paths}


def changelog_problems(reach, new_entries, areas):
    problems = []
    for area in areas:
        owed = owed_entries(reach, area)
        if not owed or not area.changelog:
            continue
        new = new_entries.get(area.name, [])
        entries = re.split(r"^## ", area.changelog.body, flags=re.M)[1:]
        affects = " ".join(line for e in entries if e.splitlines()[0].strip() in new for line in e.splitlines() if "**Affects:**" in line)
        missing = sorted(table for table in owed if f"(tables/{table}.md)" not in affects)
        if missing:
            files = sorted({path for table in missing for path in owed[table]})
            problems.append(
                f"{area.changelog.rel} has no new entry that names {', '.join(missing)}, which the change to {', '.join(files)} reaches. "
                f"Add one, link the metrics it moves beside the tables, and update those metric atoms:\n"
                [...]
            )
    return problems
```

What each model file owes, printed from the manifest of 2026-12-31:

| Changed file | Gold tables that are owed an entry |
|---|---|
| `gold/ops/fct_orders.sql`, `silver/int_kitchen__orders_enriched.sql` | `fct_orders`, `agg_kitchen_daily`, `agg_kitchen_target_monthly`, `agg_demand_factors_daily` |
| `gold/ops/agg_kitchen_daily.sql` | `agg_kitchen_daily`, `agg_kitchen_target_monthly`, `agg_demand_factors_daily` |
| `gold/ops/dim_date.sql`, `silver/market/stg_market__holidays.sql` | `dim_date`, `agg_demand_factors_daily`, `agg_load_health_daily` |
| any other gold model | itself |
| `silver/kitchen/stg_kitchen__orders.sql`, `stg_kitchen__deliveries.sql` | the four of `fct_orders.sql` and `agg_load_health_daily` |
| `silver/kitchen/stg_kitchen__kitchens.sql` | `dim_kitchen` |
| `silver/int_wallet__account_day.sql`, `utilities/util_calendar.sql` | `dim_account`, `fct_savings_daily` |
| `silver/wallet/stg_wallet__accounts.sql` | `agg_savings_flow_daily`, `dim_account`, `fct_savings_daily` |
| `silver/wallet/stg_wallet__transactions.sql` | the same three and `agg_load_health_daily` |
| `silver/wallet/stg_wallet__daily_rates.sql` | `fct_savings_daily` |
| `silver/app/stg_app__events.sql` | `fct_deposit_funnel_daily`, `agg_load_health_daily` |
| `silver/market/stg_market__fx_daily.sql`, `stg_market__oil_daily.sql`, `stg_market__gold_daily.sql`, `stg_market__weather_daily.sql` | `agg_demand_factors_daily` |
| `silver/ops/stg_ops__monthly_targets.sql` | `agg_kitchen_target_monthly` |
| `silver/ops/stg_ops__trailing_4w_rating.sql` | none: no gold model reads it |

**G24. A changed model has a new changelog entry that names every gold table it reaches.** Break it: in
`dbt/models/silver/int_wallet__account_day.sql`, raise the balance that makes an account count as funded, from
`end_balance >= 1 as is_funded` to `end_balance >= 10000 as is_funded`. Commit that file alone. No gold file
changed and every gold column keeps its name and type, so ground and the offline eval pass. Gate fails and prints
the entry to paste:

```text
$ python tools/detect.py --base <commit before the edit> --head HEAD --out plan.json
$ python tools/gate.py --plan plan.json
- kb/savings/changelog.md has no new entry that names dim_account, fct_savings_daily, which the change to dbt/models/silver/int_wallet__account_day.sql reaches. Add one, link the metrics it moves beside the tables, and update those metric atoms:
      ## <what changed>, <date>
      **Type:** <definition-change, or refactor when no number moves>. **Affects:** [dim_account](tables/dim_account.md), [fct_savings_daily](tables/fct_savings_daily.md).

      <which numbers moved and by how much, or that none did>
gate: contracts of 6 gold models; KB savings with 6 metrics, 4 tables and 4 gotchas; changelog entries for 2 gold models the change reaches; 1 problems
exit code 1
$ python tools/ground.py --plan plan.json
ground: 6 metrics read 14 contract columns, 4 table atoms checked against their contracts; 0 problems
exit code 0
$ python tools/eval_golden.py --plan plan.json
eval offline: 17 cases (15 answerable, 2 refusals) over 6 metrics in savings; 0 problems
exit code 0
```

Ways to answer that message, each committed and run on a scratch clone on 2026-12-26:

| Second commit | gate prints | Exit |
|---|---|---|
| A new entry is added, and its Affects line links `tables/fct_savings_daily.md` only | the message again, now for `dim_account` alone | 1 |
| A sentence about the change is added to an entry that was already there | the message again: no heading is new | 1 |
| The printed entry is pasted and left as printed | rule G25: `kb/savings/changelog.md still holds a template placeholder: <what changed>` | 1 |
| A new entry is added with a real heading, and its Affects line links both table atoms | `changelog entries for 2 gold models the change reaches; 0 problems` | 0 |

The entry of the last row:

```markdown
## An account counts as funded from 10,000, 3 March 2027
**Type:** definition-change. **Affects:** [dim_account](tables/dim_account.md), [fct_savings_daily](tables/fct_savings_daily.md).

An account now counts as funded when it holds at least 10,000 at the end of the day, up from 1. Funded accounts
fall on every day from the first load.
```

Files that feed several areas give one message per area. A commit that changes `util_calendar.sql` and
`stg_kitchen__orders.sql` prints one problem for each of the four changelogs,
and ends `changelog entries for 7 gold models the change reaches; 4 problems`.

The entry is the least the pull request owes, not all of it. The message says to link the metrics the change
moves and to update their atoms, and `CLAUDE.md` at the root lists every file that moves with a model change:
the metric atom states the new rule, and the changelog entry only says that the rule moved. Gate checks the
tables on the Affects line and nothing else of that list.

A change that moves no number needs an entry too, of type `refactor`, with one sentence that says no number moved.
A later reader then does not have to diff the SQL to learn that. CI writes nothing into the repo: the tool prints
the entry, and a person pastes it and writes the sentence.

When it runs. The rule needs a diff between two commits, so it runs on every pull request and on every push to
`main`. With `--files`, with an empty base, and without a plan (`make gate`, `make check`) there is no diff: the
rule is skipped, and the last line of gate has no `changelog entries` part. Without a manifest a model file reaches
only the model of its own name, so the rule still covers gold files, and a seed reaches every documented gold table. A seed that a fresh manifest does not hold, such as the exceptions list of the structure round, reaches nothing. To run it before pushing, commit, then:

```text
python tools/detect.py --base origin/main --head HEAD --out plan.json
python tools/gate.py --plan plan.json
```

The rule met its first real change on pull request 2, on 2026-12-27: `util_calendar.sql` now takes its last day from
the run's as-of date. `detect` followed it to `int_wallet__account_day`, `dim_account` and `fct_savings_daily`, and
the savings changelog carries one new entry that links the two gold tables:

```text
$ python tools/detect.py --base origin/main --head HEAD --out plan.json
$ python tools/gate.py --plan plan.json
gate: contracts of 6 gold models; KB kitchen_ops, savings with 10 metrics, 6 tables and 7 gotchas; changelog entries for 2 gold models the change reaches; 0 problems
exit code 0
```

The same two commands on a copy of the branch whose last commit leaves the entry out:

```text
- kb/savings/changelog.md has no new entry that names dim_account, fct_savings_daily, which the change to dbt/models/utilities/util_calendar.sql reaches. Add one, link the metrics it moves beside the tables, and update those metric atoms:
      ## <what changed>, <date>
      **Type:** <definition-change, or refactor when no number moves>. **Affects:** [dim_account](tables/dim_account.md), [fct_savings_daily](tables/fct_savings_daily.md).

      <which numbers moved and by how much, or that none did>
gate: contracts of 6 gold models; KB kitchen_ops, savings with 10 metrics, 6 tables and 7 gotchas; changelog entries for 2 gold models the change reaches; 1 problems
exit code 1
```

The entry as first written said that the daily tables end on the as-of date. Only two of them do, because
`int_wallet__account_day` is the one model that reads the calendar. The rule passed that sentence: it checks which
tables an entry links, and cannot read whether its claim is true. A review of the pull request caught it.

### 5.7 Semantic view rule: the committed views are the ones the KB generates

```python
# tools/generated.py:4-9, called through problems() of tools/build_semantic.py from tools/gate.py:190-191
def file_problems(render, kb_root, out, name, target):
    try:
        text = render(kb_root)
    except ValueError as error:
        return [str(error)]
    return [] if out.exists() and out.read_text(encoding="utf-8") == text else [f"{name} is not what the KB generates; run make {target} and commit the file"]
```

**G27. The semantic views are up to date** (`tools/gate.py:190-191`). `make semantic` writes `snowflake/semantic/kitchen_revenue.sql` and `snowflake/semantic/load_health.sql`, one per area in `VIEWS` of `tools/build_semantic.py`, from the
metric atoms with `serve: semantic` and their table atoms. The rule generates each text again and compares it with the committed file, so a
formula cannot change in the KB and stay old in the view. It runs only when no other gate rule fails, because a broken atom is named by its
own rule first. An atom the view cannot express, such as a snapshot metric, a definition without a full stop or a metric of an area without a view, is named here too. Break it: in
`kitchen_ops/metrics/orders.md`, `numerator: sum(orders)` becomes `numerator: sum(orders) + 0`.

```text
$ python tools/gate.py
- snowflake/semantic/kitchen_revenue.sql is not what the KB generates; run make semantic and commit the file
gate: contracts of 11 gold models; KB data_health, kitchen_ops, market, savings with 13 metrics, 11 tables and 10 gotchas; 1 problems
exit code 1
```

A pull request that edits only the generated file does not start the gate. It starts the test round, where
`test_the_committed_file_is_what_the_kb_generates` compares the same two texts.

### 5.8 Glossary rule: the plugin says what the KB says

The rule runs the same function as G27, through `problems()` of `tools/build_glossary.py`.

**G28. The glossary of the plugin is up to date** (`tools/gate.py:190-191`). `make glossary` writes `plugin/kitchen-analytics/references/glossary.md`
from the metric atoms with `serve: semantic`, the load sources of their tables, every gotcha they link and the rules of `kb/rules.md`. A semantic view cannot carry a gotcha or a rule, so
the analyst plugin reads them there. Like G27, the rule generates the text again, compares it with the committed file and runs only when no other gate rule fails. Break it: in
`kitchen_ops/gotchas/recent-days-can-restate.md`, `end the period four days before` becomes `end the period five days before`.
A link under Gotchas to a web address, or one with a title, passes rule G14 and is named here:
`orders links to https://example.com/trap.md under Gotchas, which the glossary cannot follow`.

```text
$ python tools/gate.py
- plugin/kitchen-analytics/references/glossary.md is not what the KB generates; run make glossary and commit the file
gate: contracts of 11 gold models; KB data_health, kitchen_ops, market, savings with 13 metrics, 11 tables and 10 gotchas; 1 problems
exit code 1
$ python tools/build_glossary.py
glossary: wrote plugin/kitchen-analytics/references/glossary.md
exit code 0
$ python tools/gate.py
gate: contracts of 11 gold models; KB data_health, kitchen_ops, market, savings with 13 metrics, 11 tables and 10 gotchas; 0 problems
exit code 0
```

A pull request that edits only the glossary starts the test round and not the gate, and `test_the_committed_file_is_what_the_kb_generates` in
`tests/test_build_glossary.py` compares the same two texts.

### 5.9 Manifest rule: the file that says what moves together is up to date

**G29. The manifest of the knowledge base is up to date** (`tools/gate.py:190-191`). `make manifest` writes `kb/manifest.yml` from the atoms, `kb/rules.md`
and the cases under `evals/golden/`. For each atom the file names the atoms it links to and is linked from, the golden cases that test it and the generated
files it feeds. A case stands at its metric and at each gold table in its `expected_sql`, and a case the agent must refuse stands at the index of its area.
The rule runs the same function as G27, and like G27 only when no other gate rule fails. The tool needs no `dbt parse`. Break it: copy
`evals/golden/kitchen_ops/K01.yaml` to `K18.yaml` and give it the id K18.

```text
$ python tools/gate.py
- kb/manifest.yml is not what the KB generates; run make manifest and commit the file
gate: contracts of 11 gold models; KB data_health, kitchen_ops, market, savings with 13 metrics, 11 tables and 10 gotchas; 1 problems
exit code 1
```

### 5.10 What gate does not prove

- That a definition is true. The gate checks shape and internal agreement, not whether the business would agree
  with the sentence.
- That the warehouse table matches the contract. dbt enforces a contract when it builds, and CI builds nothing
  without a Snowflake secret. With one, `dbt_ci` does (section 15.1).
- That a key is unique in the data. Each of the 28 layered models declares a `unique` and a `not_null` test on its key in
  its yml file; a key of several columns has `not_null` on each column and one
  `dbt_utils.unique_combination_of_columns` on the model. The manifest holds 120 generic tests and 14 singular
  tests. They run on `dbt build`, and CI builds nothing today, so CI only proves that they parse. Since
  2026-12-26 the structure round of section 13 fails a model that declares no key test.
- That a changelog entry is true. Rule G24 proves that an entry exists, is new and names the model. Whether its
  sentence matches the SQL is for the person who reviews the pull request.
- That the atoms were rewritten. The entry tells a reader that a definition moved. The Definition section of the
  metric atom is still the author's to update, and no rule compares it with the SQL.
- That everything that can hide a wrong gold number is logged. Rule G24 does not look at a singular test or the yml file of a
  model. Run on a scratch clone on 2026-12-29: a commit that changes `_savings__models.yml` and a singular test gives `0 problems` and
  no `changelog entries` part.
- That a macro or a line of `dbt_project.yml` moves every table the gate names. It may move one or none, and an entry of type
  `refactor` says so.
- That a column named in a formula exists in dbt. That is the next round.
- That Snowflake accepts the semantic views or that their numbers equal gold. `tools/check_semantic.py` compares each metric with gold after a
  build. It is run by hand and has not run yet.
- That a skill of the plugin agrees with the KB. The skills are written by hand, and the rule compares the glossary only.

## 6. ground: does the knowledge base agree with dbt?

- **Runs for:** any change that puts a KB area in scope.
- **Command:** `python tools/ground.py --plan plan.json` (`ci.yml:142`), after `make parse`.
- **Code:** `tools/ground.py`, 69 lines. The rules on columns and types:

```python
# tools/ground.py:9-37
def ground_problems(areas, models_):
    problems, columns, metrics, tables = [], set(), 0, 0
    for area in areas:
        for m in area.metrics.values():
            metrics += 1
            name = m.meta.get("model")
            contract = models_.get(name)
            if not contract or contract["schema"] != "gold":
                problems.append(f"{m.rel} reads {name}, which is not a gold model in the dbt manifest")
                continue
            missing = [c for c in m.meta.get("columns") or [] if c not in contract["columns"]]
            if missing:
                problems.append(f"{m.rel} reads {missing}, not in the {name} contract")
            columns |= {(name, c) for c in m.meta.get("columns") or []}
        for t in area.tables.values():
            tables += 1
            contract = models_.get(t.name)
            if not contract:
                problems.append(f"{t.rel} documents {t.name}, which is not in the dbt manifest")
                continue
            documented = {row[0]: row[1].lower() for row in table_rows(t.section("Columns")) if len(row) > 1}
            for column, data_type in contract["columns"].items():
                if column not in documented:
                    problems.append(f"{t.rel} leaves out contract column {column}")
                elif documented[column] != data_type:
                    problems.append(f"{t.rel} documents {column} as {documented[column]}, the contract says {data_type}")
            for column in sorted(set(documented) - set(contract["columns"])):
                problems.append(f"{t.rel} documents {column}, which is not in the {t.name} contract")
    return problems, metrics, len(columns), tables
```

- **Baseline today:**

```text
$ python tools/ground.py
ground: 13 metrics read 36 contract columns, 11 table atoms checked against their contracts; 0 problems
exit code 0
```

Gate compares the KB with its own template. Ground compares it with the dbt contracts, so it is the round that
notices when dbt changes and the KB does not.

**R1. A metric reads a gold model** (`:16`). Break it: in `balance.md`, `model: int_wallet__account_day`, a silver
model.

```text
$ python tools/ground.py
- kb/savings/metrics/balance.md reads int_wallet__account_day, which is not a gold model in the dbt manifest
ground: 10 metrics read 20 contract columns, 6 table atoms checked against their contracts; 1 problems
exit code 1
```

**R2. Every column a metric lists is in that model's contract** (`:19`). Break it: `columns: [date_day, aum_total]`.

```text
$ python tools/ground.py
- kb/savings/metrics/balance.md reads ['aum_total'], not in the fct_savings_daily contract
ground: 10 metrics read 21 contract columns, 6 table atoms checked against their contracts; 1 problems
exit code 1
```

**R3. A table atom's model exists in dbt** (`:26`). Break it: copy the atom to `tables/fct_revenue_daily.md`.

```text
$ python tools/ground.py
- kb/savings/tables/fct_revenue_daily.md documents fct_revenue_daily, which is not in the dbt manifest
ground: 10 metrics read 21 contract columns, 7 table atoms checked against their contracts; 1 problems
exit code 1
```

**R4. A table atom lists every contract column** (`:31`). Break it: delete the `interest_amount` row from
`tables/fct_savings_daily.md`.

```text
$ python tools/ground.py
- kb/savings/tables/fct_savings_daily.md leaves out contract column interest_amount
ground: 10 metrics read 21 contract columns, 6 table atoms checked against their contracts; 1 problems
exit code 1
```

**R5. A documented type equals the contract type** (`:33`). Break it: document `funded_accounts` as `numeric`.

```text
$ python tools/ground.py
- kb/savings/tables/fct_savings_daily.md documents funded_accounts as numeric, the contract says int64
ground: 10 metrics read 21 contract columns, 6 table atoms checked against their contracts; 1 problems
exit code 1
```

**R6. A table atom lists no column the contract lacks** (`:35`). Break it: add a row for `aum_usd`.

```text
$ python tools/ground.py
- kb/savings/tables/fct_savings_daily.md documents aum_usd, which is not in the fct_savings_daily contract
ground: 10 metrics read 21 contract columns, 6 table atoms checked against their contracts; 1 problems
exit code 1
```

**R7. The case the round exists for: a column is renamed in dbt only.** In `_savings__models.yml`, `aum_end`
becomes `balance_end`, then `dbt parse`. No KB file changed, and three rules fire:

```text
$ python tools/ground.py
- kb/savings/metrics/balance.md reads ['aum_end'], not in the fct_savings_daily contract
- kb/savings/tables/fct_savings_daily.md leaves out contract column balance_end
- kb/savings/tables/fct_savings_daily.md documents aum_end, which is not in the fct_savings_daily contract
ground: 10 metrics read 21 contract columns, 6 table atoms checked against their contracts; 3 problems
exit code 1
```

**R8. A table atom names load sources that load health measures** (`:46-49`). `load_sources` in the frontmatter says which feeds the columns of the table
come from, and the agent looks those up in `agg_load_health_daily` before it gives a number (rule 10 of `kb/rules.md`). A wrong name would find no day, and the
warning would be lost. The known names are the accepted values of `load_source` in the dbt project, read by `load_sources()` in `tools/kb.py:108-111`.

```python
# tools/ground.py:40-50
def source_problems(areas, known):
    problems = []
    for table in (table for area in areas for table in area.tables.values()):
        declared = table.meta.get("load_sources")
        if declared == "none":
            continue
        if not isinstance(declared, list) or not declared:
            problems.append(f"{table.rel} needs a list of names under load_sources, or none")
        elif set(declared) - known:
            problems.append(f"{table.rel} names load sources {sorted(set(declared) - known)}, and agg_load_health_daily knows {sorted(known)}")
    return problems
```

Break it: in `tables/fct_savings_daily.md`, `load_sources: [wallet_accounts]`, then `load_sources: []`.

```text
$ python tools/ground.py
- kb/savings/tables/fct_savings_daily.md names load sources ['wallet_accounts'], and agg_load_health_daily knows ['app_events', 'kitchen_deliveries', 'kitchen_orders', 'wallet_transactions']
ground: 13 metrics read 36 contract columns, 11 table atoms checked against their contracts; 1 problems
exit code 1
$ python tools/ground.py
- kb/savings/tables/fct_savings_daily.md needs a list of names under load_sources, or none
ground: 13 metrics read 36 contract columns, 11 table atoms checked against their contracts; 1 problems
exit code 1
```

### What ground does not prove

- That a table atom names the right load sources. A source that is known and wrong passes, and so does `none`.
- That the SQL of the model computes what the atom says. It compares names and types.
- That the manifest is current. It reads `dbt/target/manifest.json`, so every job runs `make parse` first
  (`ci.yml:141`).

## 7. eval: is the golden set sound, and does gold equal a recompute from silver?

The tool has three stages. Offline it checks the golden cases themselves. With a warehouse it checks the gold tables
against a query that recomputes the number from silver. With a warehouse and a model key it asks a model each question and compares
the answers (section 7.4). CI runs the first stage, and the second only when a secret is set. It never calls a model.

- **Runs for:** KB areas in scope, plus `golden:<area>` and `evals` changes.
- **Commands:** offline `python tools/eval_golden.py --plan plan.json` (`ci.yml:163`). Live, only with the
  secret: `python tools/eval_golden.py --plan plan.json --live --target prod --as-of latest` (`ci.yml:165`).
- **Code:** `tools/eval_golden.py`, 417 lines. Template: `evals/template_case.yaml`.
- **Baseline today:**

```text
$ python tools/eval_golden.py
eval offline: 38 cases (32 answerable, 6 refusals) over 13 metrics in data_health, kitchen_ops, market, savings; 0 problems
exit code 0
```

A real answerable case, `evals/golden/savings/S01.yaml`:

```yaml
id: S01
area: savings
question: What was the savings balance at the end of last month?
expected_sql: |
  select aum_end
  from {gold}.fct_savings_daily
  where date_day = last_day(dateadd(month, -1, dateadd(day, 1, date '{as_of}')))
check_sql: |
  select round(sum(end_balance), 2)
  from {silver}.int_wallet__account_day
  where date_day = last_day(dateadd(month, -1, dateadd(day, 1, date '{as_of}')))
rubric:
  metric: balance
  filters:
    - date_day is the last day of last month
  grain: one day for the whole product
  aggregation: the end-of-day snapshot of that day, never a sum of days
```

`expected_sql` is the answer from gold. `check_sql` is the same answer worked out again from silver, by a second
route. `{as_of}` is the day the run is for; the tool fills it in, so the case never asks the clock what day it is. A real refusal case, `S16.yaml`:

```yaml
id: S16
area: savings
question: What is the average lifetime value of a savings customer?
expect_refusal: true
rubric:
  missing: customer lifetime value
  refusal: says the knowledge base has no lifetime value metric and the savings data holds no revenue or cost, then hands the question to an analyst
```

### 7.1 Rules for one case

```python
# tools/eval_golden.py:67-105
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
```

**E1. Same keys as the template** (`:64`). Break it: append `answer: 42` to `S01.yaml`.

```text
$ python tools/eval_golden.py
- evals/golden/savings/S01.yaml has keys ['answer', 'area', 'check_sql', 'expected_sql', 'id', 'question', 'rubric'], evals/template_case.yaml has ['area', 'check_sql', 'expected_sql', 'id', 'question', 'rubric']
eval offline: 30 cases (26 answerable, 4 refusals) over 10 metrics in kitchen_ops, savings; 1 problems
exit code 1
```

**E14. Same rubric keys as the template** (`:68`). Break it: add `note: extra` under `rubric`.

```text
$ python tools/eval_golden.py
- evals/golden/savings/S01.yaml rubric has ['aggregation', 'filters', 'grain', 'metric', 'note'], the template has ['aggregation', 'filters', 'grain', 'metric']
eval offline: 30 cases (26 answerable, 4 refusals) over 10 metrics in kitchen_ops, savings; 1 problems
exit code 1
```

**E2. The id is the file name and the area is the folder** (`:71`). Break it: `id: S99`.

```text
$ python tools/eval_golden.py
- evals/golden/savings/S01.yaml must carry id S01 and area savings
eval offline: 30 cases (26 answerable, 4 refusals) over 10 metrics in kitchen_ops, savings; 1 problems
exit code 1
```

**E15. A case does not read the clock** (`:73`). A case that reads `current_date` answers for the day it is run, so
a run for an older day would be compared with today's numbers. The rule looks for the clock functions of port rule R5 in any case, such as
`current_timestamp` and `getdate()`, and it reads both queries. Break it: the `expected_sql` filter of `S01.yaml` becomes
`last_day(dateadd(month, -1, getdate()))`.

```text
$ python tools/eval_golden.py
- evals/golden/savings/S01.yaml reads getdate; write date '{as_of}' so the case answers for the run's as-of date
eval offline: 35 cases (30 answerable, 5 refusals) over 12 metrics in kitchen_ops, market, savings; 1 problems
exit code 1
```

What a case writes instead, and what each form replaced in the 26 cases on 2026-12-27:

| A case writes | It means | It replaced |
|---|---|---|
| `date '{as_of}'` | the day the run is for | yesterday by the clock |
| `dateadd(day, -6, date '{as_of}')` | the first of the last seven days | today minus 7 days |
| `dateadd(day, 1, date '{as_of}')`, inside a month or week expression | the day after the as-of | today |

The third row keeps the added day on purpose. Seen from the last day of a month, "last month" is that same month,
because the run happens the next morning. Each old and new expression was computed, in BigQuery form, for the 730 days from
2026-01-01 and none differs. Written without the added day, the month expression differs on 24 of them, the last
day of each month, starting with 2026-01-31.

**E3. No template placeholder** (`:76`). Break it: `question: <the question>`.

```text
$ python tools/eval_golden.py
- evals/golden/savings/S01.yaml still holds a template placeholder: <the question>
eval offline: 30 cases (26 answerable, 4 refusals) over 10 metrics in kitchen_ops, savings; 1 problems
exit code 1
```

**E4. A refusal is stale once the KB defines the term** (`:79-83`). When a metric is added, the case that expected
a refusal for it must become an answerable case. Break it: in `S16.yaml`, `missing: net inflow`.

```text
$ python tools/eval_golden.py
- evals/golden/savings/S16.yaml expects a refusal for 'net inflow', which the KB now defines as savings/net_flow; make it an answerable case
eval offline: 30 cases (26 answerable, 4 refusals) over 10 metrics in kitchen_ops, savings; 1 problems
exit code 1
```

**E5. The metric exists in the area's KB** (`:85`). Break it: `metric: aum_total`.

```text
$ python tools/eval_golden.py
- evals/golden/savings/S01.yaml asks about aum_total, which kb/savings does not define
eval offline: 30 cases (26 answerable, 4 refusals) over 10 metrics in kitchen_ops, savings; 1 problems
exit code 1
```

**E6. The rubric lists at least one filter** (`:87`). Every answer has at least a period. Break it: `filters: []`.

```text
$ python tools/eval_golden.py
- evals/golden/savings/S01.yaml rubric lists no filter; every answer has at least a period
eval offline: 30 cases (26 answerable, 4 refusals) over 10 metrics in kitchen_ops, savings; 1 problems
exit code 1
```

**E7. `expected_sql` reads the model behind the metric** (`:91`). Break it: read `{gold}.agg_savings_flow_daily`.

```text
$ python tools/eval_golden.py
- evals/golden/savings/S01.yaml expected_sql does not read fct_savings_daily, the model behind balance
eval offline: 30 cases (26 answerable, 4 refusals) over 10 metrics in kitchen_ops, savings; 1 problems
exit code 1
```

**E8. `expected_sql` does not read silver** (`:93`). Break it: read `{silver}.int_wallet__account_day`. E7 fires
with it:

```text
$ python tools/eval_golden.py
- evals/golden/savings/S01.yaml expected_sql does not read fct_savings_daily, the model behind balance
- evals/golden/savings/S01.yaml expected_sql reads silver; the answer must come from gold
eval offline: 30 cases (26 answerable, 4 refusals) over 10 metrics in kitchen_ops, savings; 2 problems
exit code 1
```

**E9. `check_sql` reads silver only** (`:95`). If the check read gold, it would compare gold with itself. Break it:
point `check_sql` at `{gold}.fct_savings_daily`.

```text
$ python tools/eval_golden.py
- evals/golden/savings/S01.yaml check_sql must recompute the answer from silver only
eval offline: 30 cases (26 answerable, 4 refusals) over 10 metrics in kitchen_ops, savings; 1 problems
exit code 1
```

**E10. A model named under `{gold}` is gold, under `{silver}` is silver** (`:97-99`). Break it: write
`{silver}.fct_savings_daily`.

```text
$ python tools/eval_golden.py
- evals/golden/savings/S01.yaml reads {silver}.fct_savings_daily, which is not a silver model
eval offline: 30 cases (26 answerable, 4 refusals) over 10 metrics in kitchen_ops, savings; 1 problems
exit code 1
```

### 7.2 Rules for the set

```python
# tools/eval_golden.py:113-135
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
```

**E13. An id is used once across all areas** (`:113`). Break it: copy `S01.yaml` into `evals/golden/kitchen_ops/`.
E2 and E5 fire with it:

```text
$ python tools/eval_golden.py
- evals/golden/kitchen_ops/S01.yaml must carry id S01 and area kitchen_ops
- evals/golden/kitchen_ops/S01.yaml asks about balance, which kb/kitchen_ops does not define
- evals/golden/savings/S01.yaml reuses id S01 from evals/golden/kitchen_ops/S01.yaml
eval offline: 31 cases (27 answerable, 4 refusals) over 10 metrics in kitchen_ops, savings; 3 problems
exit code 1
```

**E11. Each metric has at least 2 cases** (`:126-128`, `MIN_CASES_PER_METRIC = 2` on line 17). Break it: delete
`S02.yaml` and `S03.yaml`.

```text
$ python tools/eval_golden.py
- kb/savings/metrics/balance.md has 1 golden cases, it needs 2
eval offline: 28 cases (24 answerable, 4 refusals) over 10 metrics in kitchen_ops, savings; 1 problems
exit code 1
```

**E12. Each area has at least one case the agent must refuse** (`:129`). The market area has no metric, so its one case is a
refusal. Break it: delete `S16.yaml` and `S17.yaml`.

```text
$ python tools/eval_golden.py
- evals/golden/savings has no case the agent must refuse
eval offline: 28 cases (26 answerable, 2 refusals) over 10 metrics in kitchen_ops, savings; 1 problems
exit code 1
```

### 7.3 The live comparison

```python
# tools/eval_golden.py:139-145
def matches(answer, check, tolerance=0.005, smallest=0.0001):
    if answer is None or check is None:
        return False
    if not (isinstance(answer, Number) and isinstance(check, Number)):
        return answer == check
    difference = round(abs(float(answer) - float(check)), 10)
    return difference <= max(tolerance * abs(float(check)), smallest)
```

Both queries run on Snowflake for one as-of and return one value each (`:152-160`). A query without a row gives no value.
`--target` names the build to read (`:380-384`):

| Target | Gold and silver |
|---|---|
| `dev` | `ANALYTICS_DEV`, in schemas that start with `DBT_DEV_SCHEMA`, `dbt_dev` by default |
| `staging` | `ANALYTICS_STAGING`, in `analytics_gold` and `analytics_silver` |
| `prod` | the database of `DW_DATABASE`, `ANALYTICS` by default, in `gold` and `silver` |

`--live` needs `--as-of`, a date or the word `latest`, which reads the last `date_day` of `agg_kitchen_daily`; without it the tool stops
before any query (`:361-362`). When that table is empty there is no latest day: the tool names the table and exits 1 (`:401-403`). Numbers match within 0.5% of the check value,
or within 0.0001 when that is more: one step of the four decimals the rates are rounded to, which counts for a value below 0.02. Any other values must be equal,
and a missing value never matches. Each run writes its own file, `evals/results/<as-of>-<run time>.json`, where `_meta` holds the `as_of`
the run was for and `generated_at`, the time it ran (`:303-308`). A mismatch prints as `S01: gold answers X, silver recomputes Y`.

**This step has never run in CI.** The repo has no `SNOWFLAKE_ACCOUNT` secret, so the report row reads:

```text
| eval live | warehouse secret | skipped | no SNOWFLAKE_ACCOUNT secret, so gold and silver were not compared on Snowflake |
```

With the secret, the step reads the gold and silver of production as `PLATFORM_CI`. It fails while production has not been built, so the first build of production comes before the secret.

The tests cover `matches`, `render`, `live_checks`, `latest` and the refusals of `--as-of` with a stand-in for the client. No query has run on Snowflake.

### 7.4 The agent stage

`python tools/eval_golden.py --agent --target staging --as-of YYYY-MM-DD`, or `make agent-eval TARGET=staging AS_OF=YYYY-MM-DD`. The target is `staging` or `prod`. It runs by hand and never in CI: it needs a model key,
costs tokens, and two runs can give different results. The SDK is pinned in `requirements-agent.txt`, which CI does not install.

| Variable | Meaning |
|---|---|
| `ANTHROPIC_API_KEY` | the key of the model provider; an empty one stops the run before any connection |
| `AGENT_MODEL` | the model id; there is no default, so a result always names a model someone chose |
| `AGENT_TOKEN_CAP` | tokens for the whole run, 500000 when unset. Anything but a whole number stops the run before any connection |

For each case:

1. **Prompt** (`:164-172`). `kb/rules.md`, then the index, metric atoms, table atoms and gotchas of the area, then the question and the reply contract. No file under `evals/` is opened for it.
   The KB text goes as its own content block, marked for the provider's cache, so the next question of the same area reads it from there while the cache lives, five minutes after its last use.
2. **Reply** (`:175-201`). One fenced `sql` block with one statement, or one line that starts with `REFUSE:`. Anything else is `invalid` and is not sent to the warehouse.
3. **Run.** The statement and `expected_sql` run for the same as-of, as `PLATFORM_ANALYST` on `PLATFORM_MCP_WH`, with a 30 second statement timeout (`:395-397`). `matches` compares the two answers by the rule of section 7.3. A result with more than one row or column is a miss.
4. **A miss is explained** (`:204-211`). The tool lists the gold tables and contract columns that `expected_sql` names and the statement does not, and the tables only the statement names. When no table is missing, a second model call marks `metric`, `filters`, `grain` and `aggregation` of the rubric as held or not. These marks never change the outcome.

What the gate refuses in a statement:

| Refused | Why |
|---|---|
| a first word other than `select` or `with` | it is not a read |
| `insert`, `update`, `delete`, `merge`, `into`, `procedure` | each writes, or runs code, after a `with` or inside a `select` |
| `;` and `->>` | more than one statement |
| `--`, `//`, `/*` and `#`, also inside a text value | each starts a comment. A carriage return or another line character inside one can end it for Snowflake and not for SQLFluff, or the other way round, and so hide a subquery |
| a table that is neither `{gold}.<table>` nor a `with` name of the statement | the KB answers from gold only |
| anything else as a source after `from`, `join` or a comma: a function such as `to_query(...)` or `flatten(...)`, a semantic view, `values` | it can name an object outside gold |
| `sqlfluff` | a comment that starts with it can change the dialect the gate reads the statement in |
| `{silver}`, `@`, `table`, `identifier`, `result_scan`, `nextval` | silver, a stage, a table function, a name built from text, an earlier result, a sequence |
| `$` | a text between `$tag$` can hide a subquery, because SQLFluff reads it as one value and Snowflake documents only `$$`. The sign also starts a session variable and stands in `system$...` |
| `"` | SQLFluff reads `\"` inside a quoted name as an escaped quote. Snowflake's page gives two double quotes as the way to write one, so the name can end earlier there and the rest runs |
| `gold_schema` | the gate puts this name in place of `{gold}` to check the tables, so a statement that types it would look like gold |
| `setvariable` | it changes the session, which all cases share |
| `at`, `before` | time travel reads gold as it stood at another time, not as of the run |
| `ai_...`, and any function called with a schema, such as `snowflake.cortex.complete` | it costs credits or is not plain SQL |
| a clock function of port rule R5 | the date comes from the as-of |
| a statement SQLFluff cannot read as Snowflake SQL | its tables cannot be checked |

SQLFluff finds the tables, so one behind a comma, a comment or a bracket is found as well. The words and signs are looked for in the whole text, so a statement that holds one in a comment, a text value or a name is refused too, such as a `with` query named `before` or a text value with a `#`. The prompt therefore asks for no comments, no double quotes, no dollar signs and neither of the words `at` and `before`.
All 30 `expected_sql` statements pass the gate.

The gate judges the sources of a statement and the names on its list, not every function. These pass:

| Passes | What limits it |
|---|---|
| a function that names an object in a text value, such as `get_ddl(...)`, and a user-defined function | the grants of `PLATFORM_ANALYST` |
| a table without a schema that has the name of a `with` query, as in `with stg as (select a from stg)` | the grants, and the schema the session stands in |
| `current_user()`, `last_query_id()`, `getvariable(...)` | nothing. They read the session and no table |
| `random()`, `uuid_string()`, `seq4()` | nothing. The answer can differ between two runs |
| a join of two gold tables without a condition | the 30 second timeout |

The grants must cover gold and nothing else that holds data. They are the second lock for a table outside gold, and no lock for the last three rows.

| Outcome | When |
|---|---|
| `match`, `miss` | the statement ran, and its answer agrees with the expected one or does not |
| `refused` | an answerable case got a refusal; it counts as no match |
| `refusal_held`, `answered_a_refusal` | a case the agent must refuse got a refusal, or got a statement, which is not run |
| `invalid` | the reply is neither |
| `error` | one step failed, or the model did not finish its reply. The message goes to the result file and says which step failed: the model call, the reading of the reply, the agent's query or the expected query, and the next case runs |
| `no_privilege` | the warehouse refused the agent's query or the expected one for a missing privilege (`:246-247`). The run stops there, because every later reply would be paid for and refused too |
| `no_credits` | the message of the warehouse names a resource monitor (`:242-243`), so its credits are used up. The run stops |
| `session_expired` | the session has ended (`:244-245`). The run stops |

The cap counts every token a response reports, those written to and read from the cache too. It is checked before each call, the judge's included (`:271`), so a run passes it by at most one call. The run then stops, the summary says how many cases were not asked, and the exit code is 1.
The areas are asked in turn, D01, K01, M01, S01, D02 and so on, so a run that stops early has asked about each of them.

One full run needs about 370,000 tokens by estimate: 310,000 for the 38 prompts, which hold 1.1 million characters, at 3.5 characters a token, and the rest for replies and judge calls. The owner sets the cap before the first run, and that run shows the real number.

The exit code is 0 when the run finished, whatever the score: there is no pass mark until a first run gives a baseline. It is 1 when the run passed the cap, met a missing privilege, an exhausted resource monitor or an expired session, could not start, or got an error on every case.
Every reply is kept in `evals/results/agent-<as-of>-<run time>.json`, with the model id, the last commit of `kb/` and the tokens used. Git ignores the folder. The console shows no reply.

On 2026-12-28 the stage ran with stand-ins for the model and the warehouse. The model stand-in gave the expected statement for every case but S01, which it answered from
`agg_savings_flow_daily`, and the warehouse stand-in returned the length of each statement:

```text
$ python tools/eval_golden.py --agent --target staging --as-of 2026-12-01
eval offline: 35 cases (30 answerable, 5 refusals) over 12 metrics in kitchen_ops, market, savings; 0 problems
  - S01: miss, the agent answers 114 and the case expects 152, missing tables: fct_savings_daily, extra tables: agg_savings_flow_daily, missing columns: aum_end
eval agent: 29/30 answers match, 5/5 refusals held on staging for 2026-12-01; model stub
exit code 0
```

With a warehouse stand-in that refuses every statement:

```text
$ python tools/eval_golden.py --agent --target staging --as-of 2026-12-01
eval offline: 35 cases (30 answerable, 5 refusals) over 12 metrics in kitchen_ops, market, savings; 0 problems
  - K01: no privilege, the message is in the result file
eval agent: 0/30 answers match, 0/5 refusals held on staging for 2026-12-01; model stub; stopped because PLATFORM_ANALYST lacks a privilege, 34 cases not asked
exit code 1
```

**No model has been asked yet, and no statement of an agent has run on Snowflake.** `snowflake/setup/07_governance.sql` gives `PLATFORM_ANALYST` usage on `PLATFORM_MCP_WH`
and on the gold schemas of `prod` and `staging`, and dbt grants the tables at the end of each run on those two targets. The role has no grant on `ANALYTICS_DEV`, whose tables
hold full phone numbers, so `--agent` refuses `dev` before it calls the model (`:365`). Of the users the setup scripts create, `PLATFORM_SVC`, `SIGMA_SVC` and `DEMO_ANALYST` hold the role.

Snowflake answers with the same words, "does not exist or not authorized", for a table that is missing and for one the role may not read. The tool takes them as a missing
privilege unless they name an object, a view or a function that the model made up. Made up is a name that is no gold model of the manifest, and any name without a schema, because every gold table is written with one. Only that case is then an error. A gold model that was never built therefore stops the run too.

Two of the three texts the tool takes for an expired session are in the installed connector, version 5.4.0. The third, `must authenticate again`, comes from no page that was read. Snowflake's page on resource monitors does not give the message of an exhausted one, so the tool looks for `resource monitor` in it, and no real refusal has been seen yet.

What changed on 2026-12-29: the gate refuses the four comment markers, so a statement that ends in a comment no longer passes; a made-up view, function or name without a schema no longer stops a healthy run; and an exhausted resource monitor or an expired session stops the run with exit code 1, where each remaining reply was paid for before.

### 7.5 What eval does not prove

- That an agent answers any of these questions. The agent stage exists and no model has been asked yet.
- From the agent stage, once it runs: that the agent is right on a question outside the set, that one run is typical, or that
  the rubric marks are correct. The tool compares one value, so a wrong statement can still
  give the right number for one day. The table and column names are found in the text, so a name in a comment counts as read.
- That the two queries are independent enough. A mistake made the same way in both passes.
- Offline, nothing about data. Offline proves the set is complete and points at the right layer.
- A stable answer on a warehouse. Every case takes `{as_of}` since 2026-12-27 and rule E15 keeps the clock out, but
  no live run has happened, so the SQL has not met Snowflake. On 2026-12-28 every case ran on DuckDB, with the generator's data, the
  SQL of the models and stand-ins for the Snowflake functions.
- That the last days are final. Gold and silver agreed on all 30 answerable cases for the nine days tried on DuckDB, K10 included. The
  deliveries of `aggregator_b` arrive one day late, and a completed order counts in delivery time before its delivery arrives, so
  delivery time reads low until then: 21.9 minutes for 1 December, as seen on that day. K09 to K11 count orders the same way as the metric.
- K14 for an older day. `agg_kitchen_target_monthly` holds the running month as of the last build, so K14 agrees only when `--as-of` is the
  day that build was for.
- That a dbt model stays off the clock. E15 reads golden cases only. `util_calendar` takes its last day from the
  macro `as_of()`, and a build that passes no `--vars '{as_of: YYYY-MM-DD}'` stops with the macro's message. A model
  that wrote `current_date` again would be found by `git grep`, or by the dbt test `assert_calendar_ends_at_as_of`,
  which runs with `dbt build` on a warehouse and not in CI.
- An as-of that reaches every table. Every daily table in gold filters on the as-of since 2026-12-28, and no offline check
  reads that filter. The unit tests of each model do, and they need a warehouse.

## 9. report: one table, one check

- **Runs:** always (`ci.yml:292`).
- **Command:** `python tools/ci_report.py --dir ci --needs "$NEEDS"` (`ci.yml:309`).
- **Code:** `tools/ci_report.py`, 89 lines.

```yaml
# .github/workflows/ci.yml:302-316
- uses: actions/download-artifact@v4
  with:
    path: ci
    pattern: '{plan,result-*}'
    merge-multiple: true
- env:
    NEEDS: ${{ toJSON(needs) }}
  run: python tools/ci_report.py --dir ci --needs "$NEEDS" | tee report.md >> "$GITHUB_STEP_SUMMARY"
- if: github.event_name == 'pull_request' && github.event.pull_request.head.repo.full_name == github.repository
  env:
    GH_TOKEN: ${{ github.token }}
    PR: ${{ github.event.pull_request.number }}
  run: gh pr comment "$PR" --edit-last --create-if-none --body-file report.md
- if: contains(needs.*.result, 'failure') || contains(needs.*.result, 'cancelled')
  run: exit 1
```

| Lines | What happens |
|---|---|
| 302-306 | Downloads the plan and the logs into `ci/`: `plan.json` and one log per round that ran. The pattern leaves the image out |
| 307-309 | `toJSON(needs)` hands over each round's result. The Markdown goes to `report.md` and to the run page's summary |
| 310-314 | On a pull request from this repo, `gh pr comment --edit-last --create-if-none` keeps one comment and rewrites it on each run. A fork's token cannot write, so a fork is left out |
| 315-316 | The job fails when any round failed or was cancelled |

How one row is decided (`tools/ci_report.py:35-49`):

```python
# tools/ci_report.py:35-49
for r in ROUNDS:
    reasons, result = plan["rounds"][r], needs.get(r, {}).get("result", "skipped")
    summary, found = read_log(logs.get(r, ""))
    problems += [(r, p) for p in found]
    if not reasons:
        status, summary = "skipped", "not needed by this change"
    elif r == "dbt_ci" and result == "skipped" and outputs.get("warehouse") != "true":
        status, summary = "skipped", "no SNOWFLAKE_ACCOUNT secret, so no changed model was built on Snowflake"
    elif r == "dbt_ci" and result == "skipped":
        status, summary = "not run", "it needs a pull request on which lint and gate did not fail"
    elif result == "skipped":
        status, summary = "not run", "an earlier round failed"
    else:
        status = RESULTS.get(result, result)
    lines.append(f"| {r} | {', '.join(reasons) or '-'} | {status} | {cell(summary)} |")
```

`eval live` and `image` get a row of their own, which is no round of the plan (`tools/ci_report.py:50-67`). `image` says why nothing was published until `PUBLISH_IMAGE` is `true`.

Every line a tool prints as `  - ...` is collected under Problems, and the tool's last other line becomes the
Summary cell (`tools/ci_report.py:11-15`). That is why each tool ends with one line that counts what it checked.

The real comment on pull request 2, from before the `simulate` round and the deploy job were removed. Its `simulate`
row and its last sentence are no longer printed. The report now ends with `Ask a code owner of each unit for a review.`:

```markdown
## CI report

10 changed files in 3 units: ci, ingestion, tests.

| Round | Ran because | Result | Summary |
|---|---|---|---|
| lint | ci, ingestion | passed | lint: 89 files (19 SQL, 23 Python, 3 shell, 44 YAML); 0 problems |
| test | ci, ingestion, tests | passed | 73 passed in 17.93s |
| gate | ci | passed | gate: contracts of 6 gold models; KB kitchen_ops, savings with 10 metrics, 6 tables and 7 gotchas; 0 problems |
| ground | ci | passed | ground: 10 metrics read 21 contract columns, 6 table atoms checked against their contracts; 0 problems |
| eval | ci | passed | eval offline: 30 cases (26 answerable, 4 refusals) over 10 metrics in kitchen_ops, savings; 0 problems |
| eval live | warehouse secret | skipped | no GCP_SA_KEY secret, so gold and silver were not compared on BigQuery |
| simulate | ci | passed | smoke check passed for 5bdc287 |

### Approval

| Unit | Code owners |
|---|---|
| ci | @loctu0402 |
| ingestion | @loctu0402 |
| tests | @loctu0402 |

A merge needs an approving review from a code owner of each unit, and the deploy job waits for a reviewer on the production environment.
```

### What report does not prove

That anyone has reviewed the change. The report names whom to ask, and `main` requires the `report` check but no approving review.
See section 12.

## 11. Checks added later, and what they wait for

| Check | Today | Waits for |
|---|---|---|
| Snapshot rule R8, `tests/test_landing.py` | In the repo since 2026-12-27 (section 4.2) | Done |
| Port rules R1 to R5 as a CI check | In the lint round since 2026-12-28 (section 3.6) | Done |
| dbt unit tests for `stg_kitchen__orders` | In the repo since 2026-12-28, not run: they need a warehouse | The first build on the warehouse |
| dbt unit tests for `fct_orders`: on time means completed within the window, and an incremental run reads back from the as-of | In the repo since 2026-12-28, not run | The first build on the warehouse |
| dbt unit tests for the aggregates: a day after the as-of stays out of `agg_kitchen_daily`, an incremental run of it reads back from the as-of, and a running month counts its days up to the as-of in `agg_kitchen_target_monthly` | In the repo since 2026-12-28, not run | The first build on the warehouse |
| dbt unit test for `stg_wallet__transactions`: a transaction that is loaded twice is kept once, with the status of the later load | In the repo since 2026-12-28, not run | The first build on the warehouse |
| dbt unit tests for `int_wallet__account_day`: a full build gives the balance and state of each day, and an incremental run gives the same ones for its window | In the repo since 2026-12-28, not run | The first build on the warehouse |
| dbt unit tests for the savings marts: an incremental run of each of the three daily tables reads back from the as-of, and `dim_account` shows the state on the as-of | In the repo since 2026-12-28, not run | The first build on the warehouse |
| `assert_file_raw_keys_reach_staging`: every key of the four wallet and app files in raw is in its staging model | In the repo since 2026-12-28, not run | The first build on the warehouse |
| `assert_file_loads_have_no_gap`: every day from the first load of the files to the as-of has a `files` row in `RAW.AUDIT.LOAD_LOG`. A skipped day fails it until the loader runs again with that day as its as-of. It passes when the log has no `files` row at all, because there is no first load to count from | In the repo since 2026-12-28, not run | The first build on the warehouse |
| `assert_aum_moves_only_by_flows`: the balance changes from day to day by cash in, cash out and interest only, up to the as-of. A transaction that arrives later than the window fails it | In the repo, not run on Snowflake | The first build on the warehouse |
| `assert_cube_total_row_matches_fact`: the cash in and the cash out `'all'` rows of `agg_savings_flow_daily` equal `fct_savings_daily` on amount and accounts, for each day up to the as-of on which `fct_savings_daily` has that flow. A cube row on a day without that flow in the fact is not compared | In the repo, not run on Snowflake | The first build on the warehouse |
| `no_missing_day` on the local day of `stg_wallet__transactions`, `stg_wallet__daily_rates` and `stg_app__events`, and on `date_day` of the three daily savings tables | In the repo since 2026-12-28, not run | The first build on the warehouse |
| `no_missing_day` on `fct_orders.order_date` and `agg_kitchen_daily.date_day`: every day from `calendar_start` to the as-of has a row | In the repo since 2026-12-28, not run | The first build on the warehouse |
| dbt unit tests for `agg_demand_factors_daily`: a price is carried for seven days and no longer, all orders of a day count once beside its own factors, and an incremental run gives the same orders and prices as a full build for its window | In the repo since 2026-12-28, not run | The first build on the warehouse |
| dbt unit test for `stg_ops__monthly_targets`: a target typed in two forms and a blank row give one clean row; `not_null` on its two targets and `accepted_values` on its platform | In the repo since 2027-01-02, not run | The first build on the warehouse |
| dbt unit test for `dim_date`: a day knows its week, its quarter and its payday | In the repo since 2027-01-02, not run | The first build on the warehouse |
| dbt unit test for `dim_date`: a public holiday marks its own day only | In the repo since 2026-12-28, not run | The first build on the warehouse |
| `unique` and `not_null` on the key of the five market staging models, and `not_null` on the three prices. They pass while the market tables are empty | In the repo since 2026-12-28, not run | The first build on the warehouse |
| `no_missing_day` on `agg_demand_factors_daily.date_day` | In the repo since 2026-12-28, not run | The first build on the warehouse |
| dbt unit tests for `agg_load_health_daily`: a day at 40 percent of its typical count is short, a day without rows is missing only after the first day of its source, a source with little history is ok, and an incremental run reads the weeks before its window | In the repo since 2026-12-31, run on DuckDB only (section 4.2) | The first build on the warehouse |
| `assert_recent_loads_are_complete`: the short and missing days of the as-of day and the three days before it. Its severity is `warn`, so the build goes on | In the repo since 2026-12-31, run on DuckDB only | The first build on the warehouse |
| `no_missing_day` on `agg_load_health_daily.date_day`, and the accepted values of its source and its verdict | In the repo since 2026-12-31, not run | The first build on the warehouse |
| `relationships` on the 13 keys drawn in `docs/erd.md`: each day is in `dim_date` and each kitchen in `dim_kitchen` | Two in the repo since 2026-12-28, ten since 2026-12-29 and one since 2026-12-31, not run | The first build on the warehouse |
| `assert_demand_orders_match_kitchen_total_row`: orders and net revenue of `agg_demand_factors_daily` equal the `'all'` row of `agg_kitchen_daily` for each day up to the as-of | In the repo since 2026-12-28, not run | The first build on the warehouse |
| `assert_late_deliveries_are_inside_the_lookback`: a completed order without a delivery is not older than the lookback | In the repo since 2026-12-28, not run | The first build on the warehouse |
| `assert_staging_orders_match_fact`: orders, completed orders and net amount per day are equal in `stg_kitchen__orders` and `fct_orders`. An order deleted in the source also fails it, because a merge deletes nothing. The repair, for any day of the order, is a run with `--full-refresh --select fct_orders+` and the latest as-of, which rebuilds the aggregates too | In the repo since 2026-12-28, not run | The first build on the warehouse |
| `assert_kitchen_total_row_matches_fact`: the `'all'` row of `agg_kitchen_daily` equals `fct_orders` for each day up to the as-of | In the repo since 2026-12-28, not run | The first build on the warehouse |
| `assert_open_kitchens_have_a_target`: a kitchen that was open on the first day of a month and has orders in it up to the as-of has a target for that month | In the repo since 2026-12-28, not run | The first build on the warehouse |
| `assert_ops_rating_matches_deliveries`: the average rating in the operations sheet is within 0.05 of the one recomputed from deliveries | In the repo since 2026-12-28, not run | The first build on the warehouse |
| `assert_ops_rating_is_recent`: the newest week in the rating tab ended less than 14 days before the as-of | In the repo since 2026-12-29, run on DuckDB only | The first build on the warehouse |
| `tools/check_access.py`: the analyst and the partner read masked phones, the phone reader full ones, the partner reads K03 alone and is refused on the savings the analyst reads, and each persona role reads the Cortex allowlist as `None` and lists no model | In the repo since 2026-12-28, not run | The first build on the warehouse |
| `tools/check_semantic.py`: each metric of the two semantic views equals gold for the month of the as-of, up to one part in 10^9 for the noise of adding floats | In the repo since 2026-12-28, not run | The first build on the warehouse |
| Golden cases K14 to K17, for revenue against target and net revenue | In the repo since 2026-12-28, not run on Snowflake | The first live eval |
| Golden cases D01 and D02, for the short and missing days | In the repo since 2026-12-31, not run on Snowflake | The first live eval |
| The agent stage of the eval (section 7.4) | In the repo since 2026-12-28, run with stand-ins only | The first graded run, once the warehouse exists |
| DAG rules in `tests/test_dags.py` | In the repo since 2026-12-28 (section 4.2) | Done for the six DAGs |
| Job `dag_check`, which imports the DAG files in the built image, and the unit `ops` in `detect` | In the repo since 2026-12-28 (section 14). It passed on its first run that day, with `platform_daily` alone. Run `52342226540` on commit `41adc20` loaded all six DAG files and found both lists of DAGs as expected. No task has run and the stack has never been started | The first start of the stack on the machine |
| `shellcheck` on the scripts under `ops/` | In the lint job since 2026-12-29 (section 3.3) | Done |
| Job `dbt_ci`, which builds changed models and what they feed into a schema per pull request | In the repo since 2026-12-29 (section 15.1), not run | The Snowflake secrets |
| Job `image`, which publishes the image `dag_check` checked | In the repo since 2026-12-29 (section 15.2), not run | The variable `PUBLISH_IMAGE` |
| `deploy.yml`, which runs `ops/deploy/apply.sh` on the machine, with rollback | In the repo since 2026-12-29 (section 16), not run | The secrets of the deploy |
| `ops/test/run.sh`, which runs a branch on the test stack | In the repo since 2026-12-29 (section 16), not run | The first clone of production |
| Environments `staging` and `production` with a reviewer, a required review on `main`, repository variables and secrets | None exist. Branch protection on `main` exists since 2026-12-24, with the `report` check required | The settings of the repository, set by hand |
| `pr_cleanup.yml`, which drops the schemas of a closed pull request | In the repo since 2026-12-29 (section 15.3), not run on a warehouse | The Snowflake secrets |
| Rules on the migrations of the source database, `tests/test_source_migrations.py` | In the repo since 2027-01-02 (section 4.2). The Supabase integration is connected, and its first deploy applied the two baseline files on 2027-01-02 | A migration that adds a column, merged and followed to `RAW` |
| The live source database against its migrations, `tools/source_schema.py` | In the repo since 2027-01-02 (section 4.2), not run on the source project or on the machine | The first run of `simulator_day`, or the command run by hand with the address of the source |

## 12. Gaps, stated plainly

| # | Gap today | Closes with |
|---|---|---|
| 1 | Closed on 2026-12-24. `main` is protected: the `report` check must pass, a pull request is required, admins are included. Not yet seen blocking a real red pull request. | Done |
| 2 | No reviewer anywhere: no required review on `main`. The CI report says whom to ask for a review and does not claim that one is required. | The settings of the repository, set by hand |
| 3 | The deploy has never run (section 16). | The first real deploy |
| 4 | The live comparison of gold with silver has never run in CI. | When the warehouse secrets exist |
| 5 | Skipped tests pass silently. Nothing asserts that the skip count is zero. | Not planned |
| 6 | Lint is shallow for Python and narrow for SQL: syntax only, two folders only, Snowflake dialect. | Partly: the port rules are part of lint since 2026-12-28 (section 3.6), `shellcheck` since 2026-12-29 for `ops/` alone (section 3.3). The SQL under `snowflake/setup/` is not linted |
| 7 | A new top-level folder runs lint and test only until `PATHS` knows it (section 2.5). `snowflake/` has its line since 2026-12-27, `migration/`, `plugin/`, `.claude-plugin/` and `ops/` since 2026-12-28, and `supabase/` since 2027-01-02 with the unit `ingestion`. | A line for the next new folder, when it arrives |
| 8 | No job has a timeout. | Not planned |
| 9 | The run log warns that `actions/checkout@v4`, `actions/setup-python@v5` and `actions/upload-artifact@v4` target Node.js 20 and are forced onto Node.js 24. | Not planned |
| 10 | The Snowflake setup scripts, the access policies, the semantic views, the raw loader and the history export have never run on a warehouse (section 4.4). | A run by hand on real accounts. No CI job does it |
| 11 | The raw tables script creates its tables in `RAW`, and the loader writes to the database named by `RAW_DATABASE`. | No step is named |
| 12 | Closed on 2026-12-28. The daily report and the golden case tool read Snowflake through `tools/sf.py`, and lint runs the port rules. | Done |
| 13 | The analyst plugin has never been installed, and nobody can sign in through it yet: no setup script creates the OAuth security integration it needs (`docs/architecture.md`, section Access). | A run by hand on a real account. No CI job does it |

## 13. structure: does the dbt project keep its shape?

- **Runs for units:** dbt, ci.
- **Command:** `python tools/structure.py` (`ci.yml:106`). It runs beside `lint` and `test` and waits for `detect` only.
- **Code:** `tools/structure.py`, 57 lines. The rules are not this repo's code. They are the models and tests of
  the dbt package `dbt_project_evaluator` 1.4.1, pinned in `dbt/packages.yml` with `dbt_utils` 1.4.2.
- **Baseline today:** `structure: 29 dbt_project_evaluator checks on 35 models, 18 sources and 4 exposures; 0 problems`.
  CI run `51950904432` on commit `bce6f9f`, with 16 models and 7 sources then: job `structure`, 51 seconds on a Linux runner.

### 13.1 What the package is, and where it runs

`dbt_project_evaluator` is a dbt package. It reads the graph of the project it is installed in: every model,
source, test and exposure, with its file, its parents and its config. It writes that graph into tables, then
builds one table per rule that holds the rows that break the rule. A dbt test on each table passes when the table
is empty. It checks how the project is put together. It reads no row of the project's data.

The package builds tables, so it needs a database. CI has no warehouse secret, so it builds into a DuckDB file
on the runner: the output `structure` of `dbt/profiles.yml`, file `dbt/target/structure.duckdb`. The project's own
models are parsed and never run, so their SQL does not matter to DuckDB.

On every other target the package is off. `dbt/dbt_project.yml` sets
`+enabled: "{{ (target.name == 'structure') | as_bool }}"` on its models, on its tests and on the exceptions seed.
Read from the manifest of target `dev`: 35 models and 134 tests are enabled; 48 models, 29 tests and 2 seeds are
listed as disabled. So `dbt build` on a warehouse builds none of it.

The seven models of `models/one_to_one/` are counted but not checked: the package variable `exclude_paths_from_project` in
`dbt/dbt_project.yml` names that folder. They have no YAML and are removed at the cutover. Without the variable the command
ends with 36 problems.

The build writes to `dbt/target/structure/`, not to `dbt/target/`, so it never replaces the manifest that
`detect`, `gate`, `ground` and `eval` read.

### 13.2 What the tool adds

dbt reports a broken rule as `Got 3 results, configured to warn if != 0`, which names no model. The tool runs the
build, takes the tests that did not pass from `run_results.json`, and prints the rows of the table behind each:

```python
# tools/structure.py:14-24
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
```

The package's tests have severity `warn`, so dbt itself exits 0. The tool exits 1 when it printed a problem, and
when dbt stopped before any check ran.

### 13.3 The 29 checks

Named as the package names them, grouped by its own folders. The text of each rule is in the package, under
`dbt/dbt_packages/dbt_project_evaluator/docs/rules/` after `dbt deps`.

| Group | Checks |
|---|---|
| DAG, 14 | direct join to source, duplicate sources, exposure parents materializations, hard coded references, marts or intermediate dependent on source, model fanout, multiple sources joined, rejoining of upstream concepts, root models, source fanout, staging dependent on marts or intermediate, staging dependent on staging, too many joins, unused sources |
| Documentation, 4 | undocumented models, undocumented sources, undocumented source tables, documentation coverage of 100% |
| Governance, 3 | exposures dependent on private models, public models without contract, undocumented public models |
| Performance, 1 | chained views dependencies |
| Structure, 4 | model directories, model naming conventions, source directories, test directories |
| Testing, 3 | missing primary key tests, sources without freshness, test coverage of 100% |

### 13.4 How the first run was settled

The first run on this project, on 2026-12-26, passed 20 checks and failed 9. Each was fixed in the project,
answered by declaring the repo's own convention, or recorded as an exception with its reason.

| Check that failed | Rows | Settled by |
|---|---|---|
| undocumented models, documentation coverage | 8 models, 50% | Fixed: a description for each silver model and for `util_calendar` |
| undocumented source tables | 7 | Fixed: a description for each source table |
| test directories | 19 tests | Fixed: one `_<folder>__models.yml` per folder under `silver/` and `utilities/`, as `gold/` already had |
| exposures dependent on private models | 12 | Fixed: `+access: public` on `gold` |
| undocumented public models, which appeared once gold was public | 6 models, 50 columns | Fixed: each gold column has a description, copied from the Meaning column of its KB table atom |
| missing primary key tests | 3 | Fixed: a key of several columns is tested with `dbt_utils.unique_combination_of_columns`, which replaces a `unique` test on the columns joined into one string |
| model naming conventions | 3 | Convention declared: `marts_prefixes` gains `agg_`, and `other_prefixes` is `util_` |
| source directories | 7 | Exception, below |
| rejoining of upstream concepts | 1 | Exception, removed on 2026-12-28 |

```csv
# dbt/seeds/dbt_project_evaluator_exceptions.csv
fct_name,column_name,id_to_exclude,comment
fct_source_directories,resource_name,%,Every source is declared once in models/bronze and not beside its staging models
fct_sources_without_freshness,resource_name,kitchen_history.%,The history is loaded once so its age says nothing
fct_sources_without_freshness,resource_name,kitchen.kitchens,a dimension that changes only when a kitchen opens or closes
fct_sources_without_freshness,resource_name,audit.load_log,The log carries no freshness because the tables it describes carry their own
fct_unused_sources,parent,audit.load_log,Only the test assert_file_loads_have_no_gap reads the log and no model does
fct_root_models,child,util_calendar,The calendar is generated from a start date and the as-of so it reads no model
fct_multiple_sources_joined,child,stg_kitchen__%,A kitchen staging model stacks the history and the synced table of the same entity
fct_model_directories,resource_name,stg_kitchen__%,A kitchen staging model reads two sources so the check asks for a folder of each
```

The rows about freshness and unused sources came on 2026-12-28, when the sources moved to the raw database and their number went
from 7 to 17. An `unused sources` row leaves when a staging model reads that source, so the rows of `kitchen_history`, `ops`
and `market` are gone. The last three rows came the same day: the kitchen staging models read the history beside the synced table,
and `util_calendar` stopped reading a model, which ended its `rejoining of upstream concepts` row. `dim_date` had a row too, until it
read the holidays.
The load log is source number 18. Its two rows stay, because only a test reads it.

### 13.5 Real failures

Each case adds one file to the working tree of commit `bce6f9f`, runs the command, and removes the file. Lines of
the two coverage checks are cut with `[...]`.

**A. A new gold model reads a source directly and has no YAML.** `dbt/models/gold/ops/fct_kitchen_zones.sql`
holds `select kitchen_id, city_zone from {{ source('kitchen', 'kitchens') }}`:

```text
$ python tools/structure.py
  - fct_documentation_coverage: [...] total_models=17, documented_models=16, documentation_coverage_pct=94.12, [...]
  - fct_public_models_without_contract: resource_name=fct_kitchen_zones, is_public=True, is_contract_enforced=False
  - fct_undocumented_models: resource_name=fct_kitchen_zones, model_type=marts
  - fct_undocumented_public_models: resource_name=fct_kitchen_zones, access=public, is_described=False, total_defined_columns=0, total_described_columns=0
  - fct_marts_or_intermediate_dependent_on_source: parent=kitchen.kitchens, parent_resource_type=source, child=fct_kitchen_zones, child_model_type=marts
  - fct_source_fanout: parent=kitchen.kitchens, model_children=fct_kitchen_zones, stg_kitchen__kitchens
  - fct_missing_primary_key_tests: resource_name=fct_kitchen_zones, resource_type=model, model_type=marts, is_primary_key_tested=False, number_of_tests_on_model=0, number_of_constraints_on_model=0
  - fct_test_coverage: [...] total_models=17, total_tests=46, tested_models=16, test_coverage_pct=94.12, [...]
structure: 29 dbt_project_evaluator checks on 17 models, 7 sources and 3 exposures; 8 problems
exit code 1
```

| Case | New file | Lines that name the cause | Problems |
|---|---|---|---|
| B | `silver/kitchen/stg_kitchen__zones.sql`, which selects from `ref('stg_kitchen__kitchens')` | `fct_staging_dependent_on_staging: parent=stg_kitchen__kitchens, [...] child=stg_kitchen__zones` | 5 |
| C | `silver/int_kitchen__top_orders.sql`, which selects from `analytics.gold.fct_orders` typed by hand | `fct_hard_coded_references: model=int_kitchen__top_orders, hard_coded_references=analytics.gold.fct_orders` and `fct_root_models: child=int_kitchen__top_orders` | 6 |
| D | the three files removed | `0 problems`, exit code 0 | 0 |

In B and C the other lines are the same four as in A for a model with no YAML: documentation coverage,
undocumented models, missing primary key tests and test coverage.

### 13.6 What structure does not prove

- That a model sits in the right folder. The package's folder rule knows the names `staging`, `intermediate` and
  `marts`. This repo's folders are `silver` and `gold`, and `silver` holds both `stg_` and `int_` models, so the
  folder names keep their defaults and the model directories check compares nothing here. A model's type is read
  from its prefix alone.
- That any SQL runs on the warehouse. The project's models are parsed and never executed in this round.
- That a description is true, or that it still equals the KB atom it was copied from. The gold column
  descriptions were copied once from the Meaning column of the table atoms. No rule keeps the two equal.
- That a source sits beside its staging models. The `%` exception turns that check off for every source.
- That a key test holds on data. The check proves that a model declares one.
- Anything the 2.x line of the package added. Version 2 needs dbt 2, and this project runs dbt-core 1.10.

`dbt deps` downloads the two packages from `hub.getdbt.com` and `codeload.github.com`. The setup action runs it in
every job, because `dbt parse` stops when a package of `packages.yml` is not installed.

## 14. dag_check: does Airflow load the DAGs and the alert plugin from the image?

- **Runs for units:** airflow, ops, ci. `.dockerignore` belongs to `airflow` and `requirements.txt` to `ci`. A change to a model, the
  knowledge base, a loader or a page does not build the image on a pull request. On `main` the job always runs, whatever changed (section 15.2).
- **Command:** the job itself (`ci.yml:211-269`). Its last two steps save the image for the job `image` (section 15.2). There is no `make` target, because it needs Docker.
- **Cost:** 4 minutes 4 seconds on its first run, with an empty build cache (run `52329873524` on commit `fd78f8d`, 2026-12-28).
- **State:** that run passed, when the image held one DAG. Run `52342226540` on commit `41adc20` imported all six DAG files and printed `test lists orders_intraday platform_daily` and
  `prod lists maintenance orders_intraday platform_daily refresh_test_clone simulator_day simulator_intraday`. The job loads the DAGs and runs none of their tasks, and no task has run anywhere yet.
  The Compose file is only checked for form, and the stack has never been started. The job has not been seen failing, so no failure is shown here.

| Step | Fails when |
|---|---|
| Compose accepts the file | The Compose file is not valid, or it asks for a variable that `ops/compose/.env.example` does not name |
| Build the image. The upload of Docker's build record is off, because `report` downloads every artifact of the run and failed on that one in the first run | A pinned package does not install on Python 3.12, `dbt deps` finds no package, `dbt parse` fails or a copied folder is gone |
| `airflow db migrate` | The SQLite file inside the container cannot be made. `dags list` reads its answer from it, and it ends with the container |
| `airflow dags reserialize` | It reads the DAG folder into that database, as the DAG processor does. An import error is stored and shown by the next line |
| `airflow dags list-import-errors` | A DAG file has an import error. The command then exits with 1 |
| `airflow dags list` | The DAG ids are not exactly the ones of the environment: `orders_intraday` and `platform_daily` for `test`, all six for `prod`. The list is printed first, then a line with the ids it found and the ones it expected |
| `airflow plugins` | `failure_alert` is not in the list, which is printed first, for example because one of its imports failed |

The image is built once and started twice, with `PLATFORM_ENV` at `test` and then at `prod`. Each container starts with an empty database, because `dags list` reads
the database and `dags reserialize` removes no DAG from it: in one database a DAG of the first list would still be in the second, even if `prod` had lost it. The plugin
is listed with `prod`, where it registers its listener. `SHADOW` is
`on`, so on `prod` the nightly DAG holds every step except the market feeds. `--network none` shows that loading the DAG files does not need the network.

### What dag_check does not prove

- No task runs, no connection is read and no alert is sent.
- The stack is not started. The migration of Postgres, the pool, the first user and the health checks are first seen on the machine.
- The build needs the network, so a package index that is down fails it.

## 15. dbt_ci, image and pr_cleanup: what a pull request builds, publishes and leaves behind

None of the three has done its work yet, because the repo has no secret and no variable. The run time of `dbt_ci` and of `image` has not been measured, because neither has run.
Without the secret `SNOWFLAKE_ACCOUNT` GitHub skips `dbt_ci`, and without the variable `PUBLISH_IMAGE` it skips `image`, so neither starts a machine.

### 15.1 dbt_ci: do the changed models build on Snowflake?

- **Runs for units:** dbt, ci, on a pull request, after `gate`, and only with the secret `SNOWFLAKE_ACCOUNT`.
- **Command:** the job itself (`ci.yml:172-209`), as `PLATFORM_CI_SVC` with the role `PLATFORM_CI`.
- **Writes to:** the schemas of `ANALYTICS_CI` that start with `PR_<number>_`, such as `PR_7_GOLD`.

| Step | What it does |
|---|---|
| Manifest | Downloads `manifest.json` from the published dbt docs. 200 means production is known. 404 means nothing is published yet, and then every model is built |
| As-of | `tools/latest_as_of.py` reads the largest `AS_OF` of `RAW.AUDIT.LOAD_LOG` |
| `dbt clone` | Copies the incremental models among the changed ones and what they feed from production, without copying data. They are then built as an incremental run, as in production |
| `dbt build --defer` | Builds and tests the changed models and everything after them. A model that did not change is read from production |

| Check | Code | Break it | Message |
|---|---|---|---|
| The manifest is there or is known to be missing | `ci.yml:189-193` | The docs site answers 503 | `https://<owner>.github.io/<repo>/manifest.json answered 503` |
| Raw has been loaded | `tools/latest_as_of.py:11-13` | Empty the load log | `RAW.AUDIT.LOAD_LOG is empty, so there is no as-of to build for` |
| The changed models build and their tests pass | `ci.yml:197-204` | Select a column that raw does not have | dbt's own message in the job log, and its last line with the count of errors in the report |

On 2026-12-29 `dbt ls` compared a manifest parsed for `prod` with the project parsed for `ci`: with no change `state:modified+` selected nothing, and with an edit of `fct_orders.sql` it selected that model, the three aggregates it feeds and their unit tests.

What it does not prove:

- That keys match production. `dbt_ci` hashes with the development salt, so in a cloned table the rebuilt days hold other values of `customer_key` than the days before.
- That policies and grants work. `apply_policies` runs on `prod` and `staging` only.
- That a full rebuild works. A cloned table is built for the last days alone, and a second push keeps the table the first one made.

### 15.2 image: is the image that was checked the one that is published?

- **Runs:** when `dag_check` passed and no other round it waits for failed or was cancelled, on a branch of this repo, and only while the repository variable `PUBLISH_IMAGE` is `true`. It waits for every round except `dbt_ci`, which runs on pull requests only. A round the change did not need does not hold it back.
- **Command:** the job itself (`ci.yml:271-288`).

`dag_check` saves the image after it has loaded the DAGs from it, and `image` pushes that file to `ghcr.io/<owner>/<repo>:<commit>`. It builds nothing, because a second build could give another image.

On `main` `dag_check` runs for every push, so that each merge whose rounds pass has an image, also one that changes only a model, the knowledge base or a loader, which the image holds. `tools/detect.py` decides this from the ref of the run, and the report names the reason `main`.
The cost is one image build for every merge to `main`, also for a change of a page alone. The one build time this file records is 4 minutes 4 seconds, with an empty build cache (section 14). The runner is free for this public repository.

| Check | Code | Break it | Message |
|---|---|---|---|
| No round it waits for failed | `ci.yml:272-273` | Break a test on a change that runs `dag_check` | `not run` with `dag_check or another round it waits for did not pass` in the report |
| The registry takes the image | `ci.yml:284-288` | Take `packages: write` out of the job | Docker's own message in the job log, and `failed` with `see the job log` in the report |

What it does not prove:

- That every commit has an image. A commit of a pull request that changes only a model, the knowledge base, a loader or a page has none. On `main` a push that brings several commits gives an image to the last one only, and a push with a failed round or a failed `image` has none until those jobs pass when they are run again.
- That the models of the commit build on Snowflake. `image` does not wait for `dbt_ci`.
- That the image of a pull request holds the commit in its tag and nothing else. GitHub checks out the pull request merged into its target, so what landed on the target since is in the image too. On `main` the two are the same.
- That anyone can pull it. The visibility of the package is a setting on GitHub.

### 15.3 pr_cleanup: are the schemas of a closed pull request gone?

- **Runs:** when a pull request is closed, merged or not. Without the secret it writes one line to the summary of its run and ends green.
- **Command:** `python tools/drop_ci_schemas.py --pull-request <number>` (`.github/workflows/pr_cleanup.yml`).

It drops `PR_7` and every schema that starts with `PR_7_`, never `PR_70_GOLD`. A second run finds nothing and drops nothing.

| Check | Code | Break it | Message |
|---|---|---|---|
| The CI role may drop the schema | `tools/drop_ci_schemas.py:14-16` | Create a schema `PR_7_X` with another role and grant its usage to `PLATFORM_CI` | Snowflake's own message in the job log, and the run of `pr_cleanup` is red |

It leaves schemas behind when a pull request is closed while it has a merge conflict, because GitHub then starts no workflow. Run the command by hand for that number.

## 16. The deploy and the test stack: does the commit run, and does production come back when it does not?

- **Runs:** `deploy.yml` on a push to `staging` or `main`. `run.sh` is started by a person on the machine.
- **State:** neither has run. The steps, the settings and what is left to a person are in `docs/architecture.md`, sections Deploy and Test stack.
- **Where the messages are:** the job log shows the lines that start with `DEPLOY`. The message of a tool is in `ops/deploy/logs/<commit>.log` on the machine.

| Check | Code | Break it | Message |
|---|---|---|---|
| The secrets are set | `deploy.yml:36-54` | Leave `VM_NAME` out | `Nothing was deployed from main, because these repository secrets are not set: VM_NAME` in the summary, and the run is green |
| The registry holds the image | `deploy.yml:84-89` | Turn `PUBLISH_IMAGE` off | `DEPLOY FAILED: no image for <commit>` |
| No DAG run is active | `ops/deploy/apply.sh:29-33` | Deploy during the nightly run | The runs, then `DEPLOY FAILED: a DAG run is active` |
| The commit is ahead of the checkout | `ops/deploy/apply.sh:43-45` | Run an old deploy again | `DEPLOY FAILED at step 3; rolled back to <commit>` |
| The stack starts with the new image | `ops/deploy/apply.sh:47-50` | Break the command of a service | `DEPLOY FAILED at step 4; rolled back to <commit>` |
| Every DAG file loads | `ops/deploy/apply.sh:52-54` | Import a module that does not exist | The import error, then `DEPLOY FAILED at step 5; rolled back to <commit>` |
| dbt builds, Snowflake takes the semantic views, the views agree with gold and the access rules hold | `ops/deploy/apply.sh:56-61` | Break a model that only fails on production data | The message of the tool, then `DEPLOY FAILED at step 6; rolled back to <commit>` |
| The machine says that the commit is deployed | `deploy.yml:110-111` | Name a user the machine does not have | `DEPLOY FAILED: the machine gave no result; look for ops/deploy/logs/<commit>.log on it` |
| The stack answers, and there is an image to go back to | `ops/deploy/apply.sh:25-28` and `:36-39` | Stop the stack, or take the line `AIRFLOW_IMAGE` out of `.env` | `DEPLOY FAILED: the database of the stack does not answer, ...` or `DEPLOY FAILED: ops/compose/.env has no line AIRFLOW_IMAGE, ...` |
| A branch runs the nightly chain | `ops/test/run.sh` | Break a model on the branch | `TEST RUN failed for <as_of> on <commit>`, and the exit code is 1 |

What they do not prove:

- That a rollback brings the data back. The tables of the failed commit stay until the next nightly run.
- That no DAG run starts during a deploy. The script looks once, before it changes anything.
- That the test stack is separate in its folders. `test.env` names the folders, and nothing compares them with those of production.
