DBT = cd dbt && dbt
TARGET ?= dev
BASE ?= origin/main
VM_ROOT ?= /tmp/airflow-vm
AS_OF ?= $(error set AS_OF=YYYY-MM-DD)
CUT ?= $(error set CUT=YYYY-MM-DD)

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

gate:
	python tools/gate.py

ground:
	python tools/ground.py

eval:
	python tools/eval_golden.py

check: parse lint test structure gate ground eval

plan: parse
	python tools/detect.py --base $(BASE) --head HEAD

simulate:
	bash deploy/sync_release.sh $(VM_ROOT)
	bash deploy/sync_release.sh $(VM_ROOT)
	bash deploy/smoke_check.sh $(VM_ROOT)

sources:
	python ingestion/generate.py --as-of $(AS_OF)

legacy:
	python ingestion/legacy_load.py --as-of $(AS_OF)

raw:
	python ingestion/load_raw.py --as-of $(AS_OF)

history:
	python ingestion/export_history.py --cut $(CUT)
	python ingestion/load_raw.py --source history --cut $(CUT)

build:
	$(DBT) source freshness --profiles-dir . --target $(TARGET)
	$(DBT) build --profiles-dir . --target $(TARGET) --vars '{as_of: $(AS_OF)}'

golden:
	python tools/eval_golden.py --live --target $(TARGET) --as-of $(AS_OF)

report:
	python report/daily_report.py --as-of $(AS_OF)

lineage:
	python docs/render_lineage.py

.PHONY: install parse lint test structure gate ground eval check plan simulate sources legacy raw history build golden report lineage
