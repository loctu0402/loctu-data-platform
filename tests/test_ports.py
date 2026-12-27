from ports import problems

BAD = {
    "dbt/models/gold/ops/a.sql": ("select dateadd(day, 1, d) from {{ ref('x') }}", "R1"),
    "dbt/models/gold/ops/b.sql": ("select * from {{ source('kitchen', 'orders') }}", "R2"),
    "dbt/models/silver/c.sql": ("select current_date as d from {{ ref('x') }}", "R5"),
    "tools/d.py": ("import snowflake.connector\n", "R4"),
}
GOOD = {
    "dbt/models/silver/kitchen/stg_kitchen__orders.sql": "select * from {{ source('kitchen', 'orders') }}",
    "dbt/models/gold/ops/e.sql": "{{ config(cluster_by=['order_date']) }} select {{ dbt.dateadd('day', 1, 'd') }} as d from {{ ref('x') }}",
    "tools/sf.py": "import snowflake.connector\n",
    "tools/bq.py": "from google.cloud import bigquery\n",
}


def write(root, files):
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text if isinstance(text, str) else text[0], encoding="utf-8")


def test_each_rule_reports_its_violation(tmp_path):
    write(tmp_path, BAD)
    found = problems(list(BAD), root=tmp_path)
    for name, (_, rule) in BAD.items():
        assert any(problem.startswith(f"{name}: {rule} ") for problem in found), name


def test_clean_files_report_nothing(tmp_path):
    write(tmp_path, GOOD)
    assert problems(list(GOOD), root=tmp_path) == []


def test_an_exposure_on_a_silver_model_is_reported(tmp_path):
    write(tmp_path, {"dbt/models/gold/_exposures.yml": "exposures:\n  - name: board\n    depends_on: [ref('stg_kitchen__orders')]\n",
                     "dbt/models/silver/kitchen/stg_kitchen__orders.sql": "select 1"})
    assert any(": R3 " in problem for problem in problems(["dbt/models/gold/_exposures.yml"], root=tmp_path))
