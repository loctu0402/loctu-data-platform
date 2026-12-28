with raw_keys as (
    select
        'kitchens' as table_name,
        kitchen_id as key_value,
        false as is_deleted
    from {{ source('kitchen_history', 'kitchens') }}
    union all
    select
        'kitchens' as table_name,
        kitchen_id as key_value,
        _fivetran_deleted as is_deleted
    from {{ source('kitchen', 'kitchens') }}
    union all
    select
        'orders' as table_name,
        order_id as key_value,
        false as is_deleted
    from {{ source('kitchen_history', 'orders') }}
    union all
    select
        'orders' as table_name,
        order_id as key_value,
        _fivetran_deleted as is_deleted
    from {{ source('kitchen', 'orders') }}
    union all
    select
        'deliveries' as table_name,
        order_id as key_value,
        false as is_deleted
    from {{ source('kitchen_history', 'deliveries') }}
    union all
    select
        'deliveries' as table_name,
        order_id as key_value,
        _fivetran_deleted as is_deleted
    from {{ source('kitchen', 'deliveries') }}
),

staging_keys as (
    select
        'kitchens' as table_name,
        kitchen_id as key_value
    from {{ ref('stg_kitchen__kitchens') }}
    union all
    select
        'orders' as table_name,
        order_id as key_value
    from {{ ref('stg_kitchen__orders') }}
    union all
    select
        'deliveries' as table_name,
        order_id as key_value
    from {{ ref('stg_kitchen__deliveries') }}
)

select
    raw_keys.table_name,
    raw_keys.key_value
from raw_keys
left join staging_keys on raw_keys.table_name = staging_keys.table_name and raw_keys.key_value = staging_keys.key_value
where staging_keys.key_value is null
group by raw_keys.table_name, raw_keys.key_value
having max(case when raw_keys.is_deleted then 1 else 0 end) = 0
