{% macro minutes_between(started_at, ended_at) -%}
    cast(trunc(datediff(microsecond, {{ started_at }}, {{ ended_at }}) / 1000000) as float) / 60
{%- endmacro %}
