with latest_rates as (
    {{ dedupe(source('wallet', 'daily_rates'), 'rate_date') }}
)

select
    rate_date,
    cast(annual_rate as float) as annual_rate
from latest_rates
