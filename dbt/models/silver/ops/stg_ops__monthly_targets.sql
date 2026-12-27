with latest_targets as (
    {{ dedupe(source('ops', 'monthly_targets'), 'month, kitchen_id, platform') }}
)

select
    month,
    kitchen_id,
    platform,
    target_orders,
    target_net_revenue
from latest_targets
