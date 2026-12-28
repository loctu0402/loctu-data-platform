{{ config(
    materialized='incremental',
    incremental_strategy='delete+insert',
    unique_key='date_day',
    on_schema_change='append_new_columns'
) }}

with days as (
    select
        date_day,
        is_holiday
    from {{ ref('dim_date') }}
    where
        date_day <= {{ as_of() }}
        {% if is_incremental() %}
            and date_day >= {{ dbt.dateadd('day', '-' ~ var('lookback_days'), as_of()) }}
        {% endif %}
),

kitchen_days as (
    select
        date_day,
        sum(orders) as orders,
        sum(net_revenue) as net_revenue
    from {{ ref('agg_kitchen_daily') }}
    where
        kitchen_id != 'all'
        and platform != 'all'
        and date_day <= {{ as_of() }}
        {% if is_incremental() %}
            and date_day >= {{ dbt.dateadd('day', '-' ~ var('lookback_days'), as_of()) }}
        {% endif %}
    group by date_day
),

prices as (
    select
        'usd_vnd' as price_name,
        obs_date,
        usd_vnd as price
    from {{ ref('stg_market__fx_daily') }}
    union all
    select
        'brent_usd' as price_name,
        obs_date,
        brent_usd as price
    from {{ ref('stg_market__oil_daily') }}
    union all
    select
        'gold_usd_oz' as price_name,
        obs_date,
        gold_usd_oz as price
    from {{ ref('stg_market__gold_daily') }}
),

recent_prices as (
    select
        days.date_day,
        prices.price_name,
        prices.obs_date,
        prices.price
    from days
    inner join prices
        on
            days.date_day >= prices.obs_date
            and prices.obs_date >= {{ dbt.dateadd('day', -7, 'days.date_day') }}
),

latest_prices as (
    {{ dedupe('recent_prices', 'date_day, price_name', order_by='obs_date desc') }}
),

daily_prices as (
    select
        date_day,
        max(case when price_name = 'usd_vnd' then price end) as usd_vnd,
        max(case when price_name = 'brent_usd' then price end) as brent_usd,
        max(case when price_name = 'gold_usd_oz' then price end) as gold_usd_oz
    from latest_prices
    group by date_day
)

select
    days.date_day,
    coalesce(kitchen_days.orders, 0) as orders,
    coalesce(kitchen_days.net_revenue, 0) as net_revenue,
    days.is_holiday,
    weather.rain_mm,
    weather.temp_max_c,
    daily_prices.usd_vnd,
    daily_prices.brent_usd,
    daily_prices.gold_usd_oz
from days
left join kitchen_days on days.date_day = kitchen_days.date_day
left join {{ ref('stg_market__weather_daily') }} as weather on days.date_day = weather.obs_date
left join daily_prices on days.date_day = daily_prices.date_day
