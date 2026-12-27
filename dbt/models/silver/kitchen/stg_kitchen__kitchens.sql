with kitchen_copies as (
    {{ kitchen_rows('kitchens', ['kitchen_id', 'city_zone', 'opened_on']) }}
),

latest_kitchens as (
    {{ dedupe('kitchen_copies', 'kitchen_id', order_by='_precedence desc, _loaded_at desc') }}
)

select
    kitchen_id,
    city_zone,
    opened_on
from latest_kitchens
where not _is_deleted
