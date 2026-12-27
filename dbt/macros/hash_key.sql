{% macro hash_key(column) -%}
    {%- set salt = env_var('DBT_HASH_SALT', '') -%}
    {%- if execute and target.name in ['prod', 'staging'] and not salt -%}
        {{ exceptions.raise_compiler_error("Set DBT_HASH_SALT: " ~ target.name ~ " does not hash with the development salt") }}
    {%- endif -%}
    sha2({{ column }} || '{{ salt or "dev-salt" }}')
{%- endmacro %}
