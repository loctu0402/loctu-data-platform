---
table: agg_demand_factors_daily
area: market
description: One row per day with the orders and net revenue of all kitchens beside the holiday, the weather and three market prices.
load_sources: [kitchen_orders]
---

# agg_demand_factors_daily

## Description
One row is one day, from 1 June 2026 to the as-of of the run. The orders are synthetic and the outside factors are real, so [no relationship between orders and the weather or a price means anything](../gotchas/orders-are-synthetic-prices-are-real.md). Public holidays are the exception: the generator lifts the orders on them.

A price column holds the latest price published on or before the day, as long as it is no more than seven days old. Otherwise it is null. A Saturday or Sunday without a published price [shows the last one before it](../gotchas/prices-are-carried-over-days-without-one.md). Rain and temperature are never carried: a day the feed does not have is null. While the outside data is not loaded, all of these columns are null and `is_holiday` is false. `brent_usd` and `gold_usd_oz` stay null until the oil and gold feeds are built.

Each run deletes and inserts the as-of day and the three days before it. It reads prices from before those days too, so they equal those of a full rebuild. The repair for older days is a run with `--full-refresh --select dim_date+` and the latest as-of. It rebuilds the calendar with its holidays and then this table. It is needed after the first load of market history, after a backfill, and for an observation or a holiday that arrives later than the three days. It does not rebuild the orders. For a change to older orders, run the repair of [fct_orders](../../kitchen_ops/tables/fct_orders.md), `--full-refresh --select fct_orders+` with the latest as-of, which rebuilds this table too.

## Essentials
| | |
|---|---|
| Primary key | date_day |
| Answers | The orders and net revenue of all kitchens on a day, and the holiday, weather and prices of that day. Not answerable here: whether a factor moved the orders, or anything by kitchen or platform. |
| Partition | none; filter on date_day |
| Built from | dim_date, agg_kitchen_daily, stg_market__weather_daily, stg_market__fx_daily, stg_market__oil_daily, stg_market__gold_daily |

## Columns
| Column | Type | Meaning |
|---|---|---|
| date_day | date | Local business day in Asia/Ho_Chi_Minh |
| orders | number | Orders placed with all kitchens, completed or cancelled, 0 on a day without any |
| net_revenue | number(38, 2) | Net amount of the completed orders of all kitchens, 0 on a day without any |
| is_holiday | boolean | True on a public holiday in Viet Nam, false when the feed has no holiday on the day |
| rain_mm | float | Rain of the day in Ho Chi Minh City in millimetres, null when the feed has no row for the day |
| temp_max_c | float | Highest temperature of the day in Ho Chi Minh City in Celsius, null when the feed has no row for the day |
| usd_vnd | float | Price of one US dollar in Vietnamese dong, the latest published on or before the day and at most seven days old, null otherwise |
| brent_usd | float | Price of a barrel of Brent oil in US dollars, the latest published on or before the day and at most seven days old, null otherwise |
| gold_usd_oz | float | Price of an ounce of gold in US dollars, the latest published on or before the day and at most seven days old, null otherwise |

## Query pattern
```sql
select date_day, orders, is_holiday, rain_mm, temp_max_c, usd_vnd, brent_usd, gold_usd_oz
from gold.agg_demand_factors_daily
where date_day between $start_date and $end_date
order by date_day
```

## Metrics
No certified metric reads this table. For a question about orders, use [orders](../../kitchen_ops/metrics/orders.md).
