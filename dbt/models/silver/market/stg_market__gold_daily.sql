with latest_prices as (
    {{ dedupe(source('market', 'gold_daily'), 'obs_date') }}
)

select
    obs_date,
    cast(gold_usd_oz as float) as gold_usd_oz
from latest_prices
