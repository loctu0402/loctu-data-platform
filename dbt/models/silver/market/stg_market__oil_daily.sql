with latest_prices as (
    {{ dedupe(source('market', 'oil_daily'), 'obs_date') }}
)

select
    obs_date,
    cast(brent_usd as float) as brent_usd
from latest_prices
