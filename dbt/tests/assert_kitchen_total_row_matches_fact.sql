with fact_days as (
    select
        order_date,
        count(*) as orders,
        sum(case when is_completed then 1 else 0 end) as completed_orders,
        sum(case when is_on_time then 1 else 0 end) as on_time_orders,
        round(sum(case when is_completed then net_amount else 0 end), 2) as net_revenue,
        round(sum(case when is_completed then delivery_minutes else 0 end), 1) as delivery_minutes_sum,
        sum(case when is_completed then rating else 0 end) as rating_sum,
        sum(case when is_completed and rating is not null then 1 else 0 end) as rating_count
    from {{ ref('fct_orders') }}
    where order_date <= {{ as_of() }}
    group by order_date
),

total_rows as (
    select
        date_day,
        orders,
        completed_orders,
        on_time_orders,
        net_revenue,
        delivery_minutes_sum,
        rating_sum,
        rating_count
    from {{ ref('agg_kitchen_daily') }}
    where kitchen_id = 'all' and platform = 'all' and date_day <= {{ as_of() }}
)

select
    coalesce(fact_days.order_date, total_rows.date_day) as date_day,
    fact_days.orders as fact_orders,
    total_rows.orders as total_row_orders,
    fact_days.completed_orders as fact_completed_orders,
    total_rows.completed_orders as total_row_completed_orders,
    fact_days.on_time_orders as fact_on_time_orders,
    total_rows.on_time_orders as total_row_on_time_orders,
    fact_days.net_revenue as fact_net_revenue,
    total_rows.net_revenue as total_row_net_revenue,
    fact_days.delivery_minutes_sum as fact_delivery_minutes_sum,
    total_rows.delivery_minutes_sum as total_row_delivery_minutes_sum,
    fact_days.rating_sum as fact_rating_sum,
    total_rows.rating_sum as total_row_rating_sum,
    fact_days.rating_count as fact_rating_count,
    total_rows.rating_count as total_row_rating_count
from fact_days
full outer join total_rows on fact_days.order_date = total_rows.date_day
where
    fact_days.orders is distinct from total_rows.orders
    or fact_days.completed_orders is distinct from total_rows.completed_orders
    or fact_days.on_time_orders is distinct from total_rows.on_time_orders
    or fact_days.net_revenue is distinct from total_rows.net_revenue
    or fact_days.delivery_minutes_sum is distinct from total_rows.delivery_minutes_sum
    or fact_days.rating_sum is distinct from total_rows.rating_sum
    or fact_days.rating_count is distinct from total_rows.rating_count
