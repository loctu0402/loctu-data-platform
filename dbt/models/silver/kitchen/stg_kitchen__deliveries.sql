with delivery_rows as (
    {{ kitchen_rows('deliveries', ['order_id', 'courier_type', 'picked_up_at', 'delivered_at', 'distance_km', 'rating']) }}
),

latest_deliveries as (
    {{ dedupe('delivery_rows', 'order_id', order_by='_precedence desc, _loaded_at desc') }}
)

select
    order_id,
    courier_type,
    picked_up_at,
    delivered_at,
    cast(distance_km as float) as distance_km,
    cast(rating as integer) as rating
from latest_deliveries
where not _is_deleted
