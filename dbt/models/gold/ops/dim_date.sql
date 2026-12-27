with recursive days (date_day) as (
    select cast('{{ var("calendar_start") }}' as date) as date_day
    union all
    select date_day + 1 as date_day
    from days
    where date_day < cast('{{ var("calendar_end") }}' as date)
),

numbered_days as (
    select
        date_day,
        {{ day_of_week('date_day') }} as day_of_week
    from days
)

select
    date_day,
    {{ dbt.date_trunc('month', 'date_day') }} as month_start,
    day_of_week,
    day_of_week in (6, 7) as is_weekend,
    false as is_holiday,
    cast(null as varchar) as holiday_name
from numbered_days
