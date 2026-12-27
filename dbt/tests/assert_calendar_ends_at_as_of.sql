select max(date_day) as last_day
from {{ ref('util_calendar') }}
having max(date_day) is distinct from {{ as_of() }}
