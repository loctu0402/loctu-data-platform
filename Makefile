DBT = cd dbt && dbt
TARGET ?= dev
BASE ?= origin/main
AS_OF ?= $(error set AS_OF=YYYY-MM-DD)
CUT ?= $(error set CUT=YYYY-MM-DD)
GATE ?= $(error set GATE=raw, one_to_one, layered or serving)

install:
	pip install -r requirements.txt
	$(DBT) deps

parse:
	$(DBT) parse --profiles-dir .

lint:
	python tools/lint.py

test:
	pytest -q

structure:
	python tools/structure.py

gate: parse
	python tools/gate.py

ground: parse
	python tools/ground.py

eval: parse
	python tools/eval_golden.py

check: parse lint test structure gate ground eval

plan: parse
	python tools/detect.py --base $(BASE) --head HEAD

sources:
	python ingestion/generate.py --as-of $(AS_OF)

raw:
	python ingestion/load_raw.py --as-of $(AS_OF)

history:
	python migration/export_history.py --cut $(CUT)
	python ingestion/load_raw.py --source history --cut $(CUT)

build:
	$(DBT) source freshness --profiles-dir . --target $(TARGET)
	$(DBT) build --profiles-dir . --target $(TARGET) --vars '{as_of: $(AS_OF)}'

golden:
	python tools/eval_golden.py --live --target $(TARGET) --as-of $(AS_OF)

agent-eval:
	python tools/eval_golden.py --agent --target $(TARGET) --as-of $(AS_OF)

report:
	python report/daily_report.py --as-of $(AS_OF)

parity:
	python tools/parity.py --as-of $(AS_OF)

migration-gate:
	python tools/migration_gate.py --gate $(GATE) --as-of $(AS_OF)

semantic:
	python tools/build_semantic.py

glossary:
	python tools/build_glossary.py

manifest:
	python tools/build_manifest.py

lineage:
	python docs/render_lineage.py

.PHONY: install parse lint test structure gate ground eval check plan sources raw history build golden agent-eval report parity migration-gate semantic glossary manifest lineage
