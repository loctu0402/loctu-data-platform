with latest_rates as (
    {{ dedupe(source('market', 'fx_daily'), 'obs_date') }}
)

select
    obs_date,
    cast(usd_vnd as float) as usd_vnd
from latest_rates
