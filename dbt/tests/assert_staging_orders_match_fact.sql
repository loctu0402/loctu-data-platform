with staging_days as (
    select
        order_date,
        count(*) as orders,
        sum(case when is_completed then 1 else 0 end) as completed_orders,
        sum(case when is_completed then net_amount else 0 end) as net_amount
    from {{ ref('stg_kitchen__orders') }}
    where order_date <= {{ as_of() }}
    group by order_date
),

fact_days as (
    select
        order_date,
        count(*) as orders,
        sum(case when is_completed then 1 else 0 end) as completed_orders,
        sum(case when is_completed then net_amount else 0 end) as net_amount
    from {{ ref('fct_orders') }}
    where order_date <= {{ as_of() }}
    group by order_date
)

select
    coalesce(staging_days.order_date, fact_days.order_date) as order_date,
    staging_days.orders as staging_orders,
    fact_days.orders as fact_orders,
    staging_days.completed_orders as staging_completed_orders,
    fact_days.completed_orders as fact_completed_orders,
    staging_days.net_amount as staging_net_amount,
    fact_days.net_amount as fact_net_amount
from staging_days
full outer join fact_days on staging_days.order_date = fact_days.order_date
where
    staging_days.orders is distinct from fact_days.orders
    or staging_days.completed_orders is distinct from fact_days.completed_orders
    or staging_days.net_amount is distinct from fact_days.net_amount
