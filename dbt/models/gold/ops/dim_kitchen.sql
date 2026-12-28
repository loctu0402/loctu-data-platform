select
    kitchen_id,
    city_zone,
    opened_on
from {{ ref('stg_kitchen__kitchens') }}
