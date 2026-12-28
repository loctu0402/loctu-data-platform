with demand_days as (
    select
        date_day,
        orders,
        net_revenue
    from {{ ref('agg_demand_factors_daily') }}
    where date_day <= {{ as_of() }}
),

total_rows as (
    select
        date_day,
        orders,
        net_revenue
    from {{ ref('agg_kitchen_daily') }}
    where kitchen_id = 'all' and platform = 'all' and date_day <= {{ as_of() }}
)

select
    coalesce(demand_days.date_day, total_rows.date_day) as date_day,
    demand_days.orders as demand_orders,
    total_rows.orders as total_row_orders,
    demand_days.net_revenue as demand_net_revenue,
    total_rows.net_revenue as total_row_net_revenue
from demand_days
full outer join total_rows on demand_days.date_day = total_rows.date_day
where
    demand_days.orders is distinct from coalesce(total_rows.orders, 0)
    or demand_days.net_revenue is distinct from coalesce(total_rows.net_revenue, 0)
