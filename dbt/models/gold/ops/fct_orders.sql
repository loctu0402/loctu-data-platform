{{ config(
    materialized='incremental',
    incremental_strategy='merge',
    unique_key='order_id',
    incremental_predicates=['DBT_INTERNAL_DEST.order_date >= ' ~ dbt.dateadd('day', '-' ~ var('lookback_days'), as_of())],
    on_schema_change='append_new_columns'
) }}

select
    order_id,
    kitchen_id,
    brand,
    platform,
    ordered_at,
    order_date,
    customer_phone,
    {{ hash_key('customer_phone') }} as customer_key,
    net_amount,
    is_completed,
    courier_type,
    rating,
    round(prep_minutes, 1) as prep_minutes,
    round(delivery_minutes, 1) as delivery_minutes,
    is_completed and delivery_minutes <= {{ var('on_time_minutes') }} as is_on_time
from {{ ref('int_kitchen__orders_enriched') }}
where
    order_date <= {{ as_of() }}
    {% if is_incremental() %}
        and order_date >= {{ dbt.dateadd('day', '-' ~ var('lookback_days'), as_of()) }}
    {% endif %}
