with latest_events as (
    {{ dedupe(source('app', 'events'), 'event_id') }}
)

select
    event_id,
    user_id,
    event_name,
    event_ts,
    {{ local_date('event_ts') }} as event_date
from latest_events
