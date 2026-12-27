with fact_days as (
    select
        order_date,
        count(*) as orders,
        sum(case when is_completed then 1 else 0 end) as completed_orders,
        round(sum(case when is_completed then net_amount else 0 end), 2) as net_revenue
    from {{ ref('fct_orders') }}
    where order_date <= {{ as_of() }}
    group by order_date
),

total_rows as (
    select
        date_day,
        orders,
        completed_orders,
        net_revenue
    from {{ ref('agg_kitchen_daily') }}
    where kitchen_id = 'all' and platform = 'all' and date_day <= {{ as_of() }}
)

select
    coalesce(fact_days.order_date, total_rows.date_day) as date_day,
    fact_days.orders as fact_orders,
    total_rows.orders as total_row_orders,
    fact_days.completed_orders as fact_completed_orders,
    total_rows.completed_orders as total_row_completed_orders,
    fact_days.net_revenue as fact_net_revenue,
    total_rows.net_revenue as total_row_net_revenue
from fact_days
full outer join total_rows on fact_days.order_date = total_rows.date_day
where
    fact_days.orders is distinct from total_rows.orders
    or fact_days.completed_orders is distinct from total_rows.completed_orders
    or fact_days.net_revenue is distinct from total_rows.net_revenue
