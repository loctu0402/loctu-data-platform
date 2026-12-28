select
    order_id,
    order_date
from {{ ref('fct_orders') }}
where
    is_completed
    and delivery_minutes is null
    and order_date < {{ dbt.dateadd('day', '-' ~ var('lookback_days'), as_of()) }}
