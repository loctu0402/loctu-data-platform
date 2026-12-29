{% macro dedupe(relation, key, order_by='_loaded_at desc, _source_file desc') -%}
    select * from {{ relation }} qualify row_number() over (partition by {{ key }} order by {{ order_by }}) = 1
{%- endmacro %}
