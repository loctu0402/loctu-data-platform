create or replace semantic view ANALYTICS.SEMANTIC.KITCHEN_REVENUE
    tables (
        agg_kitchen_daily as (
            select date_day, kitchen_id, platform, orders, completed_orders, on_time_orders, net_revenue
            from ANALYTICS.GOLD.AGG_KITCHEN_DAILY
            where kitchen_id != 'all' and platform != 'all'
        )
            primary key (date_day, kitchen_id, platform),
        agg_kitchen_target_monthly as (
            select month, kitchen_id, platform, net_revenue, target_net_revenue, days_elapsed, days_in_month
            from ANALYTICS.GOLD.AGG_KITCHEN_TARGET_MONTHLY
        )
            primary key (month, kitchen_id, platform),
        dim_date as ANALYTICS.GOLD.DIM_DATE
            primary key (date_day),
        dim_kitchen as ANALYTICS.GOLD.DIM_KITCHEN
            primary key (kitchen_id)
    )
    relationships (
        agg_kitchen_daily_to_dim_date as agg_kitchen_daily (date_day) references dim_date (date_day),
        agg_kitchen_daily_to_dim_kitchen as agg_kitchen_daily (kitchen_id) references dim_kitchen (kitchen_id),
        agg_kitchen_target_monthly_to_dim_date as agg_kitchen_target_monthly (month) references dim_date (date_day),
        agg_kitchen_target_monthly_to_dim_kitchen as agg_kitchen_target_monthly (kitchen_id) references dim_kitchen (kitchen_id)
    )
    dimensions (
        agg_kitchen_daily.platform as agg_kitchen_daily.platform
            comment = 'Ordering platform',
        agg_kitchen_target_monthly.platform as agg_kitchen_target_monthly.platform
            comment = 'Ordering platform the target is for',
        dim_date.date_day as dim_date.date_day
            comment = 'Calendar day',
        dim_date.week_start as dim_date.week_start
            comment = 'Monday of the week of the day',
        dim_date.month_start as dim_date.month_start
            comment = 'First day of the month of the day',
        dim_date.quarter_start as dim_date.quarter_start
            comment = 'First day of the calendar quarter of the day',
        dim_date.day_of_week as dim_date.day_of_week
            comment = 'Day of the week, from 1 for Monday to 7 for Sunday',
        dim_date.is_weekend as dim_date.is_weekend
            comment = 'True on Saturday and Sunday',
        dim_date.is_payday as dim_date.is_payday
            comment = 'True on days 1 to 3, 15 and 16 of a month, when salaries are paid',
        dim_date.is_holiday as dim_date.is_holiday
            comment = 'True on a public holiday in Viet Nam, false when the feed has no holiday on the day',
        dim_date.holiday_name as dim_date.holiday_name
            comment = 'Name of the public holiday, null on every other day',
        dim_kitchen.kitchen_id as dim_kitchen.kitchen_id
            comment = 'Kitchen identifier',
        dim_kitchen.city_zone as dim_kitchen.city_zone
            comment = 'Zone of the city the kitchen serves',
        dim_kitchen.opened_on as dim_kitchen.opened_on
            comment = 'Day the kitchen opened'
    )
    metrics (
        agg_kitchen_daily.net_revenue as sum(agg_kitchen_daily.net_revenue)
            with synonyms = ('kitchen revenue', 'revenue', 'net sales')
            comment = 'Net revenue is the subtotal minus the discount of completed orders, on the local day the customer ordered.',
        agg_kitchen_daily.on_time_rate as (sum(agg_kitchen_daily.on_time_orders)) / nullif(sum(agg_kitchen_daily.completed_orders), 0)
            with synonyms = ('on-time delivery', 'delivery sla', 'on time')
            comment = 'The on-time delivery rate is the share of completed orders dropped off within 35 minutes of the order time.',
        agg_kitchen_daily.orders as sum(agg_kitchen_daily.orders)
            with synonyms = ('order volume', 'orders placed', 'order count')
            comment = 'Orders counts every order placed with a kitchen on its local order day, whether it was completed or cancelled.',
        agg_kitchen_target_monthly.revenue_vs_target as (sum(agg_kitchen_target_monthly.net_revenue)) / nullif(sum(agg_kitchen_target_monthly.target_net_revenue * agg_kitchen_target_monthly.days_elapsed / agg_kitchen_target_monthly.days_in_month), 0)
            with synonyms = ('target attainment', 'revenue attainment', 'progress to target')
            comment = 'Revenue against target is the net revenue of a month over the part of its target that is due by the as-of. One row is one month for one kitchen and one platform. A filter on a day after the first of the month leaves the whole month out.'
    )
    comment = 'Orders, delivery and net revenue of the kitchens, generated from the knowledge base'
    execute as caller;
