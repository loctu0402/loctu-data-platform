{% macro as_of() %}
    {%- set value = var('as_of', none) -%}
    {%- if value is none and execute -%}
        {{ exceptions.raise_compiler_error("Pass --vars '{as_of: YYYY-MM-DD}': models are built for one as-of date") }}
    {%- endif -%}
    date '{{ value or "1970-01-01" }}'
{% endmacro %}
