---
name: ship-a-model-change
description: Change a dbt model so its contract, the knowledge base and the golden set move together. Use when adding, renaming or redefining any column in a silver or gold model.
---

1. Find what the change reaches: `dbt ls --select <model>+ --resource-type model` from `dbt/`. Then look up the table atom of each gold table in `kb/manifest.yml`: its entry names the atoms, golden cases and generated files that go with it.
2. Edit the SQL, then the model YAML: column, `data_type` and description. Gold models enforce their contract, so a mismatch fails the build.
3. If a gold column changes meaning or name, update the table atom in `kb/<area>/tables/` and every metric atom that lists the column. When the SQL of a gold model, or of a model or a seed that feeds one, a macro or `dbt/dbt_project.yml` changes, add an entry to `kb/<area>/changelog.md` in the same pull request, with the atom of every gold table the change reaches and of every metric it moves on its Affects line: type `definition-change` when a number moves, `refactor` when none does. The gate round fails without it. The entry does not replace the metric atom: the atom states the new rule, and `CLAUDE.md` lists every file that moves with a change.
4. After the atom is updated, run `make semantic` and commit the files of `snowflake/semantic/` that changed. The semantic views are generated from the atoms with `serve: semantic`, and the gate round fails while a file is stale. Run `make glossary` too and commit `plugin/kitchen-analytics/references/glossary.md` when it changed: the gate round checks it the same way.
5. Add or adjust a golden case in `evals/golden/<area>/`, copied from `evals/template_case.yaml`, with a `check_sql` that recomputes the answer from silver. Then run `make manifest` and commit `kb/manifest.yml` when it changed: it names the golden cases too, and the gate round checks it like the files of step 4.
6. Run `make check`. It runs every round without a warehouse: parse, lint, tests, structure, gate, ground and eval.
7. Run `dbt build --select <model>+ --vars '{as_of: YYYY-MM-DD}'` against your dev dataset and `make golden AS_OF=YYYY-MM-DD`, then open the pull request.
