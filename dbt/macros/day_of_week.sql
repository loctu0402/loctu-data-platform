{% macro day_of_week(column) -%}
    dayofweekiso({{ column }})
{%- endmacro %}
