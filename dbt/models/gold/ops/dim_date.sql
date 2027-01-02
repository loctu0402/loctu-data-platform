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
    numbered_days.date_day,
    {{ dbt.dateadd('day', '1 - numbered_days.day_of_week', 'numbered_days.date_day') }} as week_start,
    {{ dbt.date_trunc('month', 'numbered_days.date_day') }} as month_start,
    {{ dbt.date_trunc('quarter', 'numbered_days.date_day') }} as quarter_start,
    numbered_days.day_of_week,
    numbered_days.day_of_week in (6, 7) as is_weekend,
    extract(day from numbered_days.date_day) in (1, 2, 3, 15, 16) as is_payday,
    holidays.holiday_date is not null as is_holiday,
    holidays.holiday_name
from numbered_days
left join {{ ref('stg_market__holidays') }} as holidays on numbered_days.date_day = holidays.holiday_date
