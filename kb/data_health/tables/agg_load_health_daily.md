---
table: agg_load_health_daily
area: data_health
description: One row per day and load source with its row count, the typical count and whether the day is ok, short or missing.
load_sources: [kitchen_orders, kitchen_deliveries, wallet_transactions, app_events]
---

# agg_load_health_daily

## Description
One row is one day of one load source, from the first day the source holds rows to the as-of of the run. A day before that first day has no row, so it never reads as missing. The rows are counted in staging, after duplicates and deleted rows are left out.

The typical count is the median of the same weekday in the 28 days before, over the days that hold rows. It is null when fewer than three of those four days hold rows, and a day with rows is then `ok`, because nothing can be said about it. A day is `short` below half of the typical count and `missing` without a row. A low count on a public holiday can be real, so read `is_holiday` beside the verdict.

A delivery can arrive a day after its drop-off, so the count of `kitchen_deliveries` on the latest day still grows. Each run deletes and inserts the as-of day and the three days before it. The repair for older days is a run with `--full-refresh --select agg_load_health_daily` and the latest as-of. A build that stops before this table leaves the latest day without a row, and such a day was not measured.

## Essentials
| | |
|---|---|
| Primary key | date_day, load_source |
| Answers | Which days of a source are short or missing, how many rows arrived against the typical count, and from which day a source holds data. Not answerable here: why a day is short, or whether the amounts are right. |
| Partition | none; filter on date_day |
| Built from | stg_kitchen__orders, stg_kitchen__deliveries, stg_wallet__transactions, stg_app__events, dim_date |

## Columns
| Column | Type | Meaning |
|---|---|---|
| date_day | date | Local business day in Asia/Ho_Chi_Minh |
| load_source | varchar | Feed the rows came from: kitchen_orders by order day, kitchen_deliveries by drop-off day, wallet_transactions by booking day or app_events by event day |
| row_count | number | Rows of the source on the day, 0 on a day without any |
| typical_row_count | float | Median row count of the same weekday in the 28 days before, null with fewer than three such days |
| load_status | varchar | ok, short or missing |
| days_not_ok | number | 1 when load_status is short or missing, 0 when it is ok |
| first_day | date | First day on which the source holds rows |
| is_holiday | boolean | True on a public holiday in Viet Nam, false when the feed has no holiday on the day |

## Query pattern
```sql
select date_day, load_source, load_status, row_count, typical_row_count, is_holiday
from gold.agg_load_health_daily
where load_status != 'ok' and date_day between $start_date and $end_date
order by date_day, load_source
```

## Metrics
- [Short and missing days](../metrics/days_not_ok.md)
