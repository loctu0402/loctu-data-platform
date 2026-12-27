with latest_ratings as (
    {{ dedupe(source('ops', 'trailing_4w_rating'), 'week_start, kitchen_id') }}
)

select
    week_start,
    kitchen_id,
    rated_deliveries,
    avg_rating
from latest_ratings
