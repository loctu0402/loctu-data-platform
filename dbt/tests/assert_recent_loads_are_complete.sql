{{ config(severity='warn') }}

select
    date_day,
    load_source,
    row_count,
    typical_row_count,
    load_status,
    is_holiday
from {{ ref('agg_load_health_daily') }}
where
    load_status != 'ok'
    and date_day between {{ dbt.dateadd('day', '-' ~ var('lookback_days'), as_of()) }} and {{ as_of() }}
