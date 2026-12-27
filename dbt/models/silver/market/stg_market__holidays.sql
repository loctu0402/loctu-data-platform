with latest_holidays as (
    {{ dedupe(source('market', 'holidays'), 'holiday_date') }}
)

select
    holiday_date,
    holiday_name
from latest_holidays
