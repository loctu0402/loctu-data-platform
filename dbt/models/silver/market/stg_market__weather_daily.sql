with latest_weather as (
    {{ dedupe(source('market', 'weather_daily'), 'obs_date') }}
)

select
    obs_date,
    temp_max_c,
    temp_min_c,
    rain_mm
from latest_weather
