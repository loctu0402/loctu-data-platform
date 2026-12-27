{% macro kitchen_rows(table, columns) -%}
    select
        {{ columns | join(', ') }},
        _loaded_at,
        false as _is_deleted,
        0 as _precedence
    from {{ source('kitchen_history', table) }}
    union all
    select
        {{ columns | join(', ') }},
        _fivetran_synced as _loaded_at,
        _fivetran_deleted as _is_deleted,
        1 as _precedence
    from {{ source('kitchen', table) }}
{%- endmacro %}
