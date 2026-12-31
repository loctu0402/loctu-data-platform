---
table: dim_date
area: kitchen_ops
description: One row per calendar day with its month, weekday and holiday columns, to group the days in the other tables.
load_sources: none
---

# dim_date

## Description
One row is one calendar day, from 1 June 2026 to 31 December 2027. The table runs past the latest order day on purpose, so its last day says nothing about how fresh the data is. The holidays are the public holidays of Viet Nam. While the holiday feed is empty, `is_holiday` is false and `holiday_name` is null on every day. Each run builds the whole table again.

## Essentials
| | |
|---|---|
| Primary key | date_day |
| Answers | The month, the weekday, the weekend flag and the public holiday of a day. |
| Partition | none |
| Built from | stg_market__holidays, and the variables calendar_start and calendar_end |

## Columns
| Column | Type | Meaning |
|---|---|---|
| date_day | date | Calendar day |
| month_start | date | First day of the month of the day |
| day_of_week | number | Day of the week, from 1 for Monday to 7 for Sunday |
| is_weekend | boolean | True on Saturday and Sunday |
| is_holiday | boolean | True on a public holiday in Viet Nam, false when the feed has no holiday on the day |
| holiday_name | varchar | Name of the public holiday, null on every other day |

## Query pattern
```sql
select dim_date.is_weekend, sum(agg_kitchen_daily.orders) as orders
from gold.agg_kitchen_daily
inner join gold.dim_date on agg_kitchen_daily.date_day = dim_date.date_day
where agg_kitchen_daily.kitchen_id = 'all' and agg_kitchen_daily.platform = 'all'
  and agg_kitchen_daily.date_day between $start_date and $end_date
group by dim_date.is_weekend
```

## Metrics
No metric reads this table. It describes the days of [fct_orders](fct_orders.md) and [agg_kitchen_daily](agg_kitchen_daily.md).
