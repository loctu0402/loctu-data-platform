create or replace semantic view ANALYTICS.SEMANTIC.LOAD_HEALTH
    tables (
        agg_load_health_daily as (
            select date_day, load_source, row_count, typical_row_count, load_status, days_not_ok, first_day
            from ANALYTICS.GOLD.AGG_LOAD_HEALTH_DAILY
        )
            primary key (date_day, load_source),
        dim_date as ANALYTICS.GOLD.DIM_DATE
            primary key (date_day)
    )
    relationships (
        agg_load_health_daily_to_dim_date as agg_load_health_daily (date_day) references dim_date (date_day)
    )
    dimensions (
        agg_load_health_daily.load_source as agg_load_health_daily.load_source
            comment = 'Feed the rows came from: kitchen_orders by order day, kitchen_deliveries by drop-off day, wallet_transactions by booking day or app_events by event day',
        agg_load_health_daily.row_count as agg_load_health_daily.row_count
            comment = 'Rows of the source on the day, 0 on a day without any',
        agg_load_health_daily.typical_row_count as agg_load_health_daily.typical_row_count
            comment = 'Median row count of the same weekday in the 28 days before, null with fewer than three such days',
        agg_load_health_daily.load_status as agg_load_health_daily.load_status
            comment = 'ok, short or missing',
        agg_load_health_daily.first_day as agg_load_health_daily.first_day
            comment = 'First day on which the source holds rows',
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
            comment = 'Name of the public holiday, null on every other day'
    )
    metrics (
        agg_load_health_daily.days_not_ok as sum(agg_load_health_daily.days_not_ok)
            with synonyms = ('load health', 'incomplete days', 'short loads', 'missing loads')
            comment = 'Short and missing days counts the days on which a source brought less than half of its typical rows, or none at all, once for each source.'
    )
    comment = 'Days on which a source arrived in full, short or not at all, generated from the knowledge base'
    execute as caller;
