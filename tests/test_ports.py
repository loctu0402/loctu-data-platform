import ports
import pytest
from kb import git_files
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


def test_comment_markers_inside_a_string_hide_nothing(tmp_path):
    one_line, three_lines = "dbt/models/silver/k.sql", "dbt/models/silver/l.sql"
    write(tmp_path, {one_line: "select 'a--b', current_date from {{ source('a','b') }}",
                     three_lines: "select '/*' as a,\ncurrent_date,\n'*/' as b"})
    clock = "R5 reads the clock with current_date; take the date from as_of()"
    assert problems([one_line, three_lines], root=tmp_path) == [
        f"{one_line}: {clock}",
        f"{one_line}: R2 calls source() outside a staging model; read the stg_ model with ref()",
        f"{three_lines}: {clock}",
    ]


def test_a_comment_that_holds_an_apostrophe_is_skipped(tmp_path):
    path = "dbt/models/silver/m.sql"
    write(tmp_path, {path: "-- the kitchen's current_date\n/* it's current_date */\n{# it's current_date #}\nselect 'x' as a"})
    assert problems([path], root=tmp_path) == []


@pytest.mark.parametrize("text", ["", "version: 2\n", "exposures:\n", "exposures:\n  - name: board\n    depends_on:\n"])
def test_an_exposure_file_without_dependencies_reports_nothing(tmp_path, text):
    write(tmp_path, {EXPOSURES: text})
    assert problems([EXPOSURES], root=tmp_path) == []


def test_a_dependency_that_is_not_a_string_is_reported(tmp_path):
    write(tmp_path, MODELS | {EXPOSURES: exposure("5", "{name: fct_orders}", "ref('fct_orders')")})
    assert problems([EXPOSURES], root=tmp_path) == [not_gold("5"), not_gold("{'name': 'fct_orders'}")]


@pytest.mark.parametrize("dependency", [
    "ref('stg_kitchen__orders')",
    'ref("stg_kitchen__orders", v=2)',
    "ref('data_platform', 'stg_kitchen__orders')",
    "ref('data_platform', 'stg_kitchen__orders', version=2)",
])
def test_every_form_of_ref_names_its_model(tmp_path, dependency):
    write(tmp_path, MODELS | {EXPOSURES: exposure(dependency)})
    assert problems([EXPOSURES], root=tmp_path) == [not_gold("stg_kitchen__orders")]


def test_a_one_to_one_model_may_hold_warehouse_sql_and_read_raw_but_not_the_clock(tmp_path):
    text = "select dateadd(day, 1, d), current_date from {{ source('kitchen', 'orders') }}"
    one_to_one, gold = "dbt/models/one_to_one/one_to_one__n.sql", "dbt/models/gold/ops/n.sql"
    write(tmp_path, {one_to_one: text, gold: text})
    clock = "R5 reads the clock with current_date; take the date from as_of()"
    assert problems([one_to_one, gold], root=tmp_path) == [
        f"{one_to_one}: {clock}",
        f"{gold}: R1 warehouse-only function dateadd; use dbt.dateadd or a project macro",
        f"{gold}: {clock}",
        f"{gold}: R2 calls source() outside a staging model; read the stg_ model with ref()",
    ]


@pytest.mark.parametrize("text", [
    "from google.cloud import (\n    bigquery,\n)\n",
    "from google.cloud import (\n    storage,\n    bigquery as client,\n)\n",
    "from google.cloud import storage, \\\n    bigquery\n",
])
def test_a_client_imported_over_several_lines_is_reported(tmp_path, text):
    write(tmp_path, {"tools/p.py": text, "tools/q.py": "from google.cloud import (\n    storage,\n)\nbigquery = None\n"})
    assert problems(["tools/p.py", "tools/q.py"], root=tmp_path) == [
        "tools/p.py: R4 imports a warehouse client; move the warehouse calls into tools/sf.py or tools/bq.py"]


def test_a_space_before_the_bracket_hides_no_function(tmp_path):
    path = "dbt/models/gold/ops/o.sql"
    write(tmp_path, {path: "select dateadd (day, 1, d), if (a, b, c), now () from {{ ref('x') }}"})
    assert problems([path], root=tmp_path) == [
        f"{path}: R1 warehouse-only function dateadd; use dbt.dateadd or a project macro",
        f"{path}: R1 warehouse-only function if; use case when",
        f"{path}: R5 reads the clock with now; take the date from as_of()",
    ]


def test_a_jinja_if_in_brackets_is_no_function(tmp_path):
    path = "dbt/models/gold/ops/r.sql"
    write(tmp_path, {path: "{% if (true) %}select 1{% endif %}{%- if (true) %}{% endif %}{%if (true) %}{% endif %}{{ 'a' if (true) else 'b' }}"})
    assert problems([path], root=tmp_path) == []


def test_a_bracket_in_a_yaml_sentence_is_no_function(tmp_path):
    path = "dbt/models/gold/ops/_ops__models.yml"
    write(tmp_path, {path: "description: The local date (Asia/Ho_Chi_Minh), kept if (and only if) it is known by now (as_of).\n"})
    assert problems([path], root=tmp_path) == []


def test_a_function_in_yaml_is_still_reported(tmp_path):
    path = "dbt/models/gold/ops/_ops__models.yml"
    write(tmp_path, {path: "expression: if(date(opened_at) < now(), 1, 0)\n"})
    assert [problem.split("; ")[0] for problem in problems([path], root=tmp_path)] == [
        f"{path}: R1 warehouse-only function date",
        f"{path}: R1 warehouse-only function if",
        f"{path}: R5 reads the clock with now",
    ]


@pytest.mark.parametrize("name", ["date_add", "date_diff", "format_date", "parse_date", "safe_cast", "safe_divide",
                                  "timestamp_add", "timestamp_sub", "timestamp_trunc"])
def test_more_bigquery_functions_are_reported(tmp_path, name):
    path = "dbt/tests/s.sql"
    write(tmp_path, {path: f"select {name}(a, b), dbt.{name}(a, b) from {{{{ ref('x') }}}}"})
    [problem] = problems([path], root=tmp_path)
    assert problem.startswith(f"{path}: R1 warehouse-only function {name}; use ")


def test_the_start_time_of_the_dbt_run_is_a_clock(tmp_path):
    path = "dbt/models/gold/ops/u.sql"
    write(tmp_path, {path: "select '{{ run_started_at.date() }}' as d from {{ ref('x') }}"})
    assert problems([path], root=tmp_path) == [f"{path}: R5 reads the clock with run_started_at; take the date from as_of()"]


def test_a_dbt_test_may_read_a_source(tmp_path):
    path = "dbt/tests/assert_raw_keys_reach_staging.sql"
    write(tmp_path, {path: "select id from {{ source('kitchen', 'orders') }}"})
    assert problems([path], root=tmp_path) == []


def test_the_repo_breaks_no_port_rule():
    assert problems(git_files("ls-files")) == []


def test_main_returns_1_only_when_there_is_a_problem(monkeypatch):
    monkeypatch.setattr(ports, "problems", lambda paths: ["a problem"])
    assert ports.main([]) == 1
    monkeypatch.setattr(ports, "problems", lambda paths: [])
    assert ports.main([]) == 0


@pytest.mark.parametrize("name", ["current_date", "current_time", "current_timestamp", "getdate", "localtime", "localtimestamp", "sysdate", "systimestamp"])
def test_every_clock_function_of_snowflake_is_a_clock(tmp_path, name):
    path = "dbt/models/gold/ops/v.sql"
    write(tmp_path, {path: f"select {name}() as built_at from {{{{ ref('x') }}}}"})
    assert problems([path], root=tmp_path) == [f"{path}: R5 reads the clock with {name}; take the date from as_of()"]
