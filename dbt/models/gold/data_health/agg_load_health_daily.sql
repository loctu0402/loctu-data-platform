{{ config(
    materialized='incremental',
    incremental_strategy='delete+insert',
    unique_key='date_day',
    on_schema_change='append_new_columns'
) }}

with source_rows as (
    select
        'kitchen_orders' as load_source,
        order_date as date_day
    from {{ ref('stg_kitchen__orders') }}
    union all
    select
        'kitchen_deliveries' as load_source,
        {{ local_date('delivered_at') }} as date_day
    from {{ ref('stg_kitchen__deliveries') }}
    union all
    select
        'wallet_transactions' as load_source,
        txn_date as date_day
    from {{ ref('stg_wallet__transactions') }}
    union all
    select
        'app_events' as load_source,
        event_date as date_day
    from {{ ref('stg_app__events') }}
),

loaded_days as (
    select
        load_source,
        date_day,
        count(*) as row_count
    from source_rows
    where date_day <= {{ as_of() }}
    group by load_source, date_day
),

first_days as (
    select
        load_source,
        min(date_day) as first_day
    from loaded_days
    group by load_source
),

source_days as (
    select
        days.date_day,
        first_days.load_source,
        first_days.first_day,
        days.is_holiday
    from {{ ref('dim_date') }} as days
    inner join first_days on days.date_day >= first_days.first_day
    where
        days.date_day <= {{ as_of() }}
        {% if is_incremental() %}
            and days.date_day >= {{ dbt.dateadd('day', '-' ~ var('lookback_days'), as_of()) }}
        {% endif %}
),

typical_days as (
    select
        source_days.date_day,
        source_days.load_source,
        median(earlier_days.row_count) as typical_row_count
    from source_days
    inner join loaded_days as earlier_days
        on
            source_days.load_source = earlier_days.load_source
            and earlier_days.date_day in (
                {{ dbt.dateadd('day', -7, 'source_days.date_day') }},
                {{ dbt.dateadd('day', -14, 'source_days.date_day') }},
                {{ dbt.dateadd('day', -21, 'source_days.date_day') }},
                {{ dbt.dateadd('day', -28, 'source_days.date_day') }}
            )
    group by source_days.date_day, source_days.load_source
    having count(*) >= 3
),

measured_days as (
    select
        source_days.date_day,
        source_days.load_source,
        coalesce(loaded_days.row_count, 0) as row_count,
        cast(typical_days.typical_row_count as float) as typical_row_count,
        source_days.first_day,
        source_days.is_holiday
    from source_days
    left join loaded_days
        on source_days.load_source = loaded_days.load_source and source_days.date_day = loaded_days.date_day
    left join typical_days
        on source_days.load_source = typical_days.load_source and source_days.date_day = typical_days.date_day
),

judged_days as (
    select
        date_day,
        load_source,
        row_count,
        typical_row_count,
        case
            when row_count = 0 then 'missing'
            when row_count < typical_row_count * {{ var('short_load_share') }} then 'short'
            else 'ok'
        end as load_status,
        first_day,
        is_holiday
    from measured_days
)

select
    date_day,
    load_source,
    row_count,
    typical_row_count,
    load_status,
    case when load_status = 'ok' then 0 else 1 end as days_not_ok,
    first_day,
    is_holiday
from judged_days
