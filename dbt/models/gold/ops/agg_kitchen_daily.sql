{{ config(
    materialized='incremental',
    incremental_strategy='delete+insert',
    unique_key='date_day',
    on_schema_change='append_new_columns'
) }}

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
    from {{ ref('fct_orders') }}
    where
        order_date <= {{ as_of() }}
        {% if is_incremental() %}
            and order_date >= {{ dbt.dateadd('day', '-' ~ var('lookback_days'), as_of()) }}
        {% endif %}
)

select
    kitchen_orders.date_day,
    case when grouping(kitchen_orders.kitchen_id) = 1 then 'all' else kitchen_orders.kitchen_id end as kitchen_id,
    case when grouping(kitchen_orders.platform) = 1 then 'all' else kitchen_orders.platform end as platform,
    count(*) as orders,
    sum(case when kitchen_orders.is_completed then 1 else 0 end) as completed_orders,
    sum(case when kitchen_orders.is_on_time then 1 else 0 end) as on_time_orders,
    round(sum(case when kitchen_orders.is_completed then kitchen_orders.net_amount else 0 end), 2) as net_revenue,
    round(sum(case when kitchen_orders.is_completed then kitchen_orders.delivery_minutes else 0 end), 1) as delivery_minutes_sum,
    sum(case when kitchen_orders.is_completed then kitchen_orders.rating else 0 end) as rating_sum,
    sum(case when kitchen_orders.is_completed and kitchen_orders.rating is not null then 1 else 0 end) as rating_count
from kitchen_orders
group by cube (kitchen_orders.date_day, kitchen_orders.kitchen_id, kitchen_orders.platform)
having grouping(kitchen_orders.date_day) = 0
