import ports
from ports import problems

BAD = {
    "dbt/models/gold/ops/a.sql": ("select dateadd(day, 1, d) from {{ ref('x') }}", "R1"),
    "dbt/models/gold/ops/b.sql": ("select * from {{ source('kitchen', 'orders') }}", "R2"),
    "dbt/models/gold/ops/f.sql": ("select * from {{ source ('kitchen', 'orders') }}", "R2"),
    "dbt/models/silver/c.sql": ("select current_date as d from {{ ref('x') }}", "R5"),
    "tools/d.py": ("from google.cloud import bigquery\n", "R4"),
    "tools/g.py": ("import snowflake.connector\n", "R4"),
}
GOOD = {
    "dbt/models/silver/kitchen/stg_kitchen__orders.sql": "select * from {{ source('kitchen', 'orders') }}",
    "dbt/models/gold/ops/e.sql": "{{ config(post_hook='select countif(d) from t') }} select {{ dbt.dateadd('day', 1, 'd') }} as d from {{ ref('x') }}",
    "dbt/models/gold/ops/_ops__models.yml": "models:\n  - name: e\n    columns: [{name: d, data_type: int64}]\n",
    "tools/sf.py": "import snowflake.connector\n",
    "tools/bq.py": "from google.cloud import bigquery\n",
}
EXPOSURES = "dbt/models/gold/_exposures.yml"
MODELS = {
    "dbt/models/gold/ops/fct_orders.sql": "select 1",
    "dbt/models/silver/kitchen/stg_kitchen__orders.sql": "select 1",
}


def write(root, files):
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text if isinstance(text, str) else text[0], encoding="utf-8")


def exposure(*dependencies):
    return "exposures:\n  - name: board\n    depends_on:\n" + "".join(f"      - {dependency}\n" for dependency in dependencies)


def not_gold(name):
    return f"{EXPOSURES}: R3 exposure depends on {name}, which is not a gold model; point it at a gold model"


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


def test_only_the_silver_ref_of_an_exposure_is_reported(tmp_path):
    write(tmp_path, MODELS | {EXPOSURES: exposure("ref('fct_orders')", "ref('stg_kitchen__orders')")})
    assert problems([EXPOSURES], root=tmp_path) == [not_gold("stg_kitchen__orders")]


def test_an_exposure_reads_the_model_of_a_package_ref_and_refuses_a_source(tmp_path):
    dependencies = "ref('data_platform', 'fct_orders')", "ref ('stg_kitchen__orders')", "source('kitchen', 'orders')"
    write(tmp_path, MODELS | {EXPOSURES: exposure(*dependencies)})
    assert problems([EXPOSURES], root=tmp_path) == [not_gold("stg_kitchen__orders"), not_gold("source('kitchen', 'orders')")]


def test_commented_out_sql_reports_nothing(tmp_path):
    dead = "date(x), current_date, source('a', 'b')"
    write(tmp_path, {"dbt/models/gold/ops/h.sql": f"-- {dead}\n/* {dead}\n{dead} */\n{{# {dead} #}}\nselect 1"})
    assert problems(["dbt/models/gold/ops/h.sql"], root=tmp_path) == []


def test_unnest_and_the_bigquery_type_names_are_reported(tmp_path):
    path = "dbt/models/silver/i.sql"
    write(tmp_path, {path: "select cast(a as float64), cast(b as INT64) from unnest([1])"})
    assert problems([path], root=tmp_path) == [
        f"{path}: R1 warehouse-only function unnest; use a project macro",
        f"{path}: R1 warehouse-only type float64; use float",
        f"{path}: R1 warehouse-only type int64; use integer",
    ]


def test_the_date_function_says_what_to_use_instead(tmp_path):
    path = "dbt/models/silver/j.sql"
    write(tmp_path, {path: "select date(opened_at, 'UTC')"})
    assert problems([path], root=tmp_path) == [
        f"{path}: R1 warehouse-only function date; use the local_date macro for a local day, cast(... as date) otherwise"]


def test_main_returns_1_only_when_there_is_a_problem(monkeypatch):
    monkeypatch.setattr(ports, "problems", lambda paths: ["a problem"])
    assert ports.main([]) == 1
    monkeypatch.setattr(ports, "problems", lambda paths: [])
    assert ports.main([]) == 0
