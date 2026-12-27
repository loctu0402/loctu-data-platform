{{ config(
    materialized='incremental',
    incremental_strategy='delete+insert',
    unique_key='date_day',
    on_schema_change='append_new_columns'
) }}

select
    event_date as date_day,
    count(distinct case when event_name = 'open_savings_tab' then user_id end) as users_opened,
    count(distinct case when event_name = 'start_deposit' then user_id end) as users_started_deposit,
    count(distinct case when event_name = 'deposit_success' then user_id end) as users_deposited
from {{ ref('stg_app__events') }}
where
    event_date <= {{ as_of() }}
    {% if is_incremental() %}
        and event_date >= {{ dbt.dateadd('day', '-' ~ var('lookback_days'), as_of()) }}
    {% endif %}
group by event_date
