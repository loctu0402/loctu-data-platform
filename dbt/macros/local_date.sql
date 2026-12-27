{% macro local_date(column) -%}
    to_date(convert_timezone('{{ var("report_timezone") }}', {{ column }}))
{%- endmacro %}
