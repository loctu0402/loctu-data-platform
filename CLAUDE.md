# Working in this repository

Rules for an agent that changes this repository. `docs/checks.md` lists what CI enforces. This file covers what CI cannot see.

## A model change moves its knowledge with it

The knowledge base under `kb/` is what the analytics agent answers from. When SQL changes what a number means, CI sees one thing only: whether the pull request added a changelog entry that names the gold tables the change reaches. It cannot read whether the rest of the knowledge base still tells the truth. So the same pull request updates every file below that the change touches.

| File | Update it when |
|---|---|
| `kb/<area>/changelog.md` | The SQL of a gold model, or of a model that feeds one, changes. So does a seed that feeds one, any macro under `dbt/macros/`, or `dbt/dbt_project.yml`. Add one new entry. Its Affects line links every gold table the change reaches and every metric whose number moves. Type is `definition-change` when a number moves and `refactor` when none does. |
| `kb/<area>/metrics/<metric>.md` | The meaning, formula, filter or period rule of a metric changes. The frontmatter and the Definition, Formula and Example sections state the new rule. This atom is the canonical definition, so the changelog entry never stands in for it. |
| `snowflake/semantic/*.sql` | An atom with `serve: semantic`, or the table atom behind it, changes. `make semantic` writes the files; do not edit them by hand. |
| `plugin/kitchen-analytics/references/glossary.md` | An atom with `serve: semantic`, a gotcha it links or `kb/rules.md` changes. `make glossary` writes the file; do not edit it by hand. |
| `kb/manifest.yml` | An atom is added, removed or renamed, its links or its frontmatter change, or a golden case is added, removed or reads something else. `make manifest` writes the file; do not edit it by hand. |
| `kb/<area>/tables/<model>.md` | A column is added, removed, renamed, retyped or means something else, or its rows come from another load source (`load_sources`). |
| `kb/<area>/gotchas/` | The change creates or removes a trap, such as a series that breaks on the day of the change. |
| `dbt/models/**/_*__models.yml` | A column description or a contract changes. |
| `dbt/models/bronze/_bronze__sources.yml` | A file under `supabase/migrations/` adds a table or a column to the source database. A migration only adds: it never drops, renames or retypes. |
| `evals/golden/<area>/` | An expected answer changes, or the new rule needs a case. D01 and D02 repeat the value of `short_load_share`, so they move with it. |

Example: the threshold in `int_wallet__account_day.sql` that makes an account count as funded changes. The gold SQL is untouched, and the pull request still carries a changelog entry that links `dim_account`, `fct_savings_daily` and the funded accounts metric, the new rule in `kb/savings/metrics/funded_accounts.md`, and the new meaning of the column in both table atoms and in the model YAML.

Find what a change reaches before editing. Read `kb/manifest.yml` first: it names the atoms, golden cases and generated files that move with an atom. For the models downstream, run `dbt ls --select <model>+ --resource-type model` from `dbt/`. The steps are in `.claude/skills/ship-a-model-change/SKILL.md`.

## A step done by hand gets written down

CI cannot see a setting that someone made in a console. When an account is opened, a console setting is changed or a developer tool is connected, the same pull request or the next one updates the page of that platform under `docs/operations/`, with the setting, the date and the check that passed. `docs/operations/README.md` has the parts of a page and the table of accounts. A page never holds a secret value, a project id or an address.

## Before a pull request

Run `make check`. It needs no warehouse. Gate checks the changelog rule only against a git diff, so commit first and run `python tools/detect.py --base origin/main --head HEAD --out plan.json`, then `python tools/gate.py --plan plan.json`.
