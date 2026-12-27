select
    orders.order_id,
    orders.kitchen_id,
    orders.brand,
    orders.platform,
    orders.ordered_at,
    orders.order_date,
    orders.customer_phone,
    orders.gross_amount,
    orders.discount_amount,
    orders.net_amount,
    orders.is_completed,
    deliveries.courier_type,
    deliveries.rating,
    {{ minutes_between('orders.ordered_at', 'deliveries.picked_up_at') }} as prep_minutes,
    {{ minutes_between('deliveries.picked_up_at', 'deliveries.delivered_at') }} as ride_minutes,
    {{ minutes_between('orders.ordered_at', 'deliveries.delivered_at') }} as delivery_minutes
from {{ ref('stg_kitchen__orders') }} as orders
left join {{ ref('stg_kitchen__deliveries') }} as deliveries on orders.order_id = deliveries.order_id
