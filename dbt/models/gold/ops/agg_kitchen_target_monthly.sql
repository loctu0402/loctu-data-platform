with targets as (
    select
        month,
        {{ dbt.last_day('month', 'month') }} as month_end,
        kitchen_id,
        platform,
        target_orders,
        target_net_revenue
    from {{ ref('stg_ops__monthly_targets') }}
    where month <= {{ as_of() }}
),

daily_rows as (
    select
        {{ dbt.date_trunc('month', 'date_day') }} as month,
        kitchen_id,
        platform,
        orders,
        net_revenue
    from {{ ref('agg_kitchen_daily') }}
    where kitchen_id != 'all' and platform != 'all' and date_day <= {{ as_of() }}
),

actuals as (
    select
        month,
        kitchen_id,
        platform,
        sum(orders) as orders,
        sum(net_revenue) as net_revenue
    from daily_rows
    group by month, kitchen_id, platform
)

select
    targets.month,
    targets.kitchen_id,
    targets.platform,
    coalesce(actuals.orders, 0) as orders,
    coalesce(actuals.net_revenue, 0) as net_revenue,
    targets.target_orders,
    targets.target_net_revenue,
    {{ dbt.datediff('targets.month', 'least(targets.month_end, ' ~ as_of() ~ ')', 'day') }} + 1 as days_elapsed,
    {{ dbt.datediff('targets.month', 'targets.month_end', 'day') }} + 1 as days_in_month
from targets
left join actuals
    on
        targets.month = actuals.month
        and targets.kitchen_id = actuals.kitchen_id
        and targets.platform = actuals.platform
