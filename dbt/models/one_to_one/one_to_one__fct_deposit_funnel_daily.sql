{{ config(incremental_strategy='delete+insert', unique_key='date_day') }}

with latest_events as (
    {{ dedupe(source('app', 'events'), 'event_id') }}
),

events as (
    select
        user_id,
        event_name,
        to_date(convert_timezone('Asia/Ho_Chi_Minh', event_ts)) as date_day
    from latest_events
)

select
    date_day,
    count(distinct iff(event_name = 'open_savings_tab', user_id, null)) as users_opened,
    count(distinct iff(event_name = 'start_deposit', user_id, null)) as users_started_deposit,
    count(distinct iff(event_name = 'deposit_success', user_id, null)) as users_deposited
from events
where
    date_day <= {{ as_of() }}
    {% if is_incremental() %}
        and date_day >= {{ as_of() }}
    {% endif %}
group by date_day
