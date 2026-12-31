---
table: agg_kitchen_daily
area: kitchen_ops
description: One row per day per cut of kitchen and platform, with 'all' rows and rate numerators and denominators, feeding the report and the agent.
load_sources: [kitchen_orders, kitchen_deliveries]
---

# agg_kitchen_daily

## Description
One row is one day for one combination of kitchen and platform. `GROUP BY CUBE` writes a row for every combination, and `'all'` marks the rolled-up value. No rate is stored: each rate keeps its numerator and denominator, so a week, a kitchen or a platform recomputes it exactly. The last day is the as-of of the run, so a day that is still running has no row. Each run deletes and inserts the as-of day and the three days before it. An order deleted in the source stays in `fct_orders`, so it stays here too, inside the window as well. The repair for it, and for any other change to an older day, is a run with `--full-refresh --select fct_orders+` and the latest as-of, which rebuilds `fct_orders` and every table after it.

## Essentials
| | |
|---|---|
| Primary key | date_day, kitchen_id, platform |
| Answers | Orders, completed orders, on-time orders, net revenue, delivery minutes and ratings for any kitchen and platform cut, on a day or summed over days. Not answerable here: brand, courier type or anything per order. |
| Partition | none; filter on date_day |
| Built from | fct_orders |

## Columns
| Column | Type | Meaning |
|---|---|---|
| date_day | date | Local business day of the orders |
| kitchen_id | varchar | Kitchen, or 'all' for every kitchen |
| platform | varchar | Ordering platform, or 'all' for every platform |
| orders | number | Orders placed, completed or cancelled |
| completed_orders | number | Orders delivered |
| on_time_orders | number | Completed orders dropped off within the on-time window |
| net_revenue | number(38, 2) | Net amount of completed orders |
| delivery_minutes_sum | float | Total delivery minutes of completed orders |
| rating_sum | number | Total rating points of rated completed orders |
| rating_count | number | Rated completed orders |

## Query pattern
```sql
select date_day, orders, completed_orders, on_time_orders, delivery_minutes_sum
from gold.agg_kitchen_daily
where kitchen_id = 'all' and platform = 'all'
  and date_day between $start_date and $end_date
order by date_day
```

## Metrics
- [Orders](../metrics/orders.md)
- [On-time delivery rate](../metrics/on_time_rate.md)
- [Cancellation rate](../metrics/cancel_rate.md)
- [Delivery time](../metrics/delivery_time.md)
- [Net revenue](../metrics/net_revenue.md)
