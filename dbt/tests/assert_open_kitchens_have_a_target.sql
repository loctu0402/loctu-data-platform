with daily_rows as (
    select
        {{ dbt.date_trunc('month', 'date_day') }} as month,
        kitchen_id,
        orders
    from {{ ref('agg_kitchen_daily') }}
    where kitchen_id != 'all' and platform = 'all' and date_day <= {{ as_of() }}
),

kitchen_months as (
    select
        daily_rows.month,
        daily_rows.kitchen_id,
        sum(daily_rows.orders) as orders
    from daily_rows
    inner join {{ ref('dim_kitchen') }} as kitchens on daily_rows.kitchen_id = kitchens.kitchen_id
    where kitchens.opened_on <= daily_rows.month
    group by daily_rows.month, daily_rows.kitchen_id
)

select
    kitchen_months.month,
    kitchen_months.kitchen_id,
    kitchen_months.orders
from kitchen_months
left join {{ ref('agg_kitchen_target_monthly') }} as targets
    on kitchen_months.month = targets.month and kitchen_months.kitchen_id = targets.kitchen_id
where targets.kitchen_id is null
