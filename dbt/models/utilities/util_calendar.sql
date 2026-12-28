with recursive days (date_day) as (
    select cast('{{ var("calendar_start") }}' as date) as date_day
    union all
    select date_day + 1 as date_day
    from days
    where date_day < {{ as_of() }}
)

select date_day
from days
