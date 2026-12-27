with rated_deliveries as (
    select
        orders.kitchen_id,
        {{ local_date('deliveries.delivered_at') }} as delivered_date,
        deliveries.rating
    from {{ ref('stg_kitchen__deliveries') }} as deliveries
    inner join {{ ref('stg_kitchen__orders') }} as orders on deliveries.order_id = orders.order_id
    where deliveries.rating is not null
),

sheet_ratings as (
    select
        week_start,
        kitchen_id,
        avg_rating,
        {{ dbt.dateadd('day', -21, 'week_start') }} as first_day,
        {{ dbt.dateadd('day', 6, 'week_start') }} as last_day
    from {{ ref('stg_ops__trailing_4w_rating') }}
),

recomputed_ratings as (
    select
        sheet_ratings.week_start,
        sheet_ratings.kitchen_id,
        sheet_ratings.avg_rating as sheet_rating,
        avg(rated_deliveries.rating) as delivery_rating
    from sheet_ratings
    left join rated_deliveries
        on
            sheet_ratings.kitchen_id = rated_deliveries.kitchen_id
            and rated_deliveries.delivered_date between sheet_ratings.first_day and sheet_ratings.last_day
    group by sheet_ratings.week_start, sheet_ratings.kitchen_id, sheet_ratings.avg_rating
)

select
    week_start,
    kitchen_id,
    sheet_rating,
    delivery_rating
from recomputed_ratings
where delivery_rating is null or abs(sheet_rating - delivery_rating) > 0.05
