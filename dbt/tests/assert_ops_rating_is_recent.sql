with recent_weeks as (
    select week_start
    from {{ ref('stg_ops__trailing_4w_rating') }}
    where week_start between {{ dbt.dateadd('day', -19, as_of()) }} and {{ as_of() }}
)

select count(*) as recent_rows
from recent_weeks
having count(*) = 0
