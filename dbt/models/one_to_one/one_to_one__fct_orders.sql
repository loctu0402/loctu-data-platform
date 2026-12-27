{{ config(incremental_strategy='delete+insert', unique_key='order_date') }}

with order_rows as (
    {{ kitchen_rows('orders', ['order_id', 'kitchen_id', 'brand', 'platform', 'ordered_at', 'subtotal', 'discount', 'status']) }}
),

latest_orders as (
    {{ dedupe('order_rows', 'order_id', order_by='_precedence desc, _loaded_at desc') }}
),

orders as (
    select
        order_id,
        kitchen_id,
        brand,
        platform,
        ordered_at,
        to_date(convert_timezone('Asia/Ho_Chi_Minh', ordered_at)) as order_date,
        cast(subtotal as number(38, 9)) - cast(discount as number(38, 9)) as net_amount,
        status = 'completed' as is_completed
    from latest_orders
    where not _is_deleted
),

delivery_rows as (
    {{ kitchen_rows('deliveries', ['order_id', 'courier_type', 'picked_up_at', 'delivered_at', 'rating']) }}
),

latest_deliveries as (
    {{ dedupe('delivery_rows', 'order_id', order_by='_precedence desc, _loaded_at desc') }}
),

deliveries as (
    select
        order_id,
        courier_type,
        picked_up_at,
        delivered_at,
        cast(rating as integer) as rating
    from latest_deliveries
    where not _is_deleted
),

delivered_orders as (
    select
        orders.order_id,
        orders.kitchen_id,
        orders.brand,
        orders.platform,
        orders.ordered_at,
        orders.order_date,
        orders.net_amount,
        orders.is_completed,
        deliveries.courier_type,
        deliveries.rating,
        cast(trunc(datediff(microsecond, orders.ordered_at, deliveries.picked_up_at) / 1000000) as float) / 60 as prep_minutes,
        cast(trunc(datediff(microsecond, orders.ordered_at, deliveries.delivered_at) / 1000000) as float) / 60 as delivery_minutes
    from orders
    left join deliveries on orders.order_id = deliveries.order_id
)

select
    delivered_orders.order_id,
    delivered_orders.kitchen_id,
    delivered_orders.brand,
    delivered_orders.platform,
    delivered_orders.ordered_at,
    delivered_orders.order_date,
    delivered_orders.net_amount,
    delivered_orders.is_completed,
    delivered_orders.courier_type,
    delivered_orders.rating,
    round(delivered_orders.prep_minutes, 1) as prep_minutes,
    round(delivered_orders.delivery_minutes, 1) as delivery_minutes,
    delivered_orders.is_completed and delivered_orders.delivery_minutes <= 35 as is_on_time
from delivered_orders
where
    delivered_orders.order_date <= {{ as_of() }}
    {% if is_incremental() %}
        and delivered_orders.order_date >= dateadd(day, -3, {{ as_of() }})
    {% endif %}
