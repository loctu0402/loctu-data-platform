{{ config(incremental_strategy='delete+insert', unique_key='date_day') }}

with kitchen_orders as (
    select
        order_date as date_day,
        kitchen_id,
        platform,
        net_amount,
        is_completed,
        rating,
        delivery_minutes,
        is_on_time
    from {{ ref('one_to_one__fct_orders') }}
)

select
    kitchen_orders.date_day,
    iff(grouping(kitchen_orders.kitchen_id) = 1, 'all', kitchen_orders.kitchen_id) as kitchen_id,
    iff(grouping(kitchen_orders.platform) = 1, 'all', kitchen_orders.platform) as platform,
    count(*) as orders,
    sum(iff(kitchen_orders.is_completed, 1, 0)) as completed_orders,
    sum(iff(kitchen_orders.is_on_time, 1, 0)) as on_time_orders,
    round(sum(iff(kitchen_orders.is_completed, kitchen_orders.net_amount, 0)), 2) as net_revenue,
    round(sum(iff(kitchen_orders.is_completed, kitchen_orders.delivery_minutes, 0)), 1) as delivery_minutes_sum,
    sum(iff(kitchen_orders.is_completed, kitchen_orders.rating, 0)) as rating_sum,
    sum(iff(kitchen_orders.is_completed and kitchen_orders.rating is not null, 1, 0)) as rating_count
from kitchen_orders
where
    kitchen_orders.date_day <= {{ as_of() }}
    {% if is_incremental() %}
        and kitchen_orders.date_day >= dateadd(day, -3, {{ as_of() }})
    {% endif %}
group by cube (kitchen_orders.date_day, kitchen_orders.kitchen_id, kitchen_orders.platform)
having grouping(kitchen_orders.date_day) = 0
