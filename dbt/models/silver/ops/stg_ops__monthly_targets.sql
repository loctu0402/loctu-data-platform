with typed_targets as (
    select
        try_cast(
            case
                when trim(month) like '__/__/____'
                    then split_part(trim(month), '/', 3) || '-' || split_part(trim(month), '/', 2) || '-' || split_part(trim(month), '/', 1)
                else trim(month)
            end as date
        ) as month,
        trim(kitchen_id) as kitchen_id,
        replace(lower(trim(platform)), ' ', '_') as platform,
        cast(try_cast(replace(trim(target_orders), ',', '') as double) as bigint) as target_orders,
        cast(try_cast(replace(trim(target_net_revenue), ',', '') as double) as decimal(38, 2)) as target_net_revenue,
        _loaded_at,
        _source_file
    from {{ source('ops', 'monthly_targets') }}
    where trim(kitchen_id) != ''
),

latest_targets as (
    {{ dedupe('typed_targets', 'month, kitchen_id, platform') }}
)

select
    month,
    kitchen_id,
    platform,
    target_orders,
    target_net_revenue
from latest_targets
