with order_rows as (
    {{ kitchen_rows('orders', [
        'order_id', 'kitchen_id', 'brand', 'platform', 'ordered_at', 'subtotal', 'discount', 'status', 'customer_phone'
    ]) }}
),

latest_orders as (
    {{ dedupe('order_rows', 'order_id', order_by='_precedence desc, _loaded_at desc') }}
)

select
    order_id,
    kitchen_id,
    brand,
    platform,
    ordered_at,
    {{ local_date('ordered_at') }} as order_date,
    customer_phone,
    cast(subtotal as numeric(38, 9)) as gross_amount,
    cast(discount as numeric(38, 9)) as discount_amount,
    cast(subtotal as numeric(38, 9)) - cast(discount as numeric(38, 9)) as net_amount,
    status = 'completed' as is_completed
from latest_orders
where not _is_deleted
