{% macro hash_key(column) -%}
    sha2({{ column }} || '{{ env_var('DBT_HASH_SALT', 'dev-salt') }}')
{%- endmacro %}
