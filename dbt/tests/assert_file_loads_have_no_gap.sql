with file_loads as (
    select distinct as_of
    from {{ source('audit', 'load_log') }}
    where source = 'files'
),

first_load as (
    select min(as_of) as first_day
    from file_loads
)

select calendar.date_day
from {{ ref('util_calendar') }} as calendar
inner join first_load on calendar.date_day >= first_load.first_day
left join file_loads on calendar.date_day = file_loads.as_of
where file_loads.as_of is null
