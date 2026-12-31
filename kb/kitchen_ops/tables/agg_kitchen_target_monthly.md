---
table: agg_kitchen_target_monthly
area: kitchen_ops
description: One row per month, kitchen and platform with orders and net revenue so far beside the full-month targets.
load_sources: [kitchen_orders]
---

# agg_kitchen_target_monthly

## Description
One row is one month for one kitchen and one platform that has a target. `orders` and `net_revenue` run up to the as-of, while the targets are for the full month. `days_elapsed` and `days_in_month` are there to scale a target to the days that have passed. The table has no `'all'` row, so its rows add up.

A kitchen that opens during a month has no target for that month, so its orders of that month are not here. K05 opened on 21 July 2026, and its first row is August. For total orders or revenue, read [agg_kitchen_daily](agg_kitchen_daily.md).

## Essentials
| | |
|---|---|
| Primary key | month, kitchen_id, platform |
| Answers | Orders and net revenue of a month beside their targets, for any kitchen and platform. Not answerable here: a day, a week, or a month that starts after the as-of. |
| Partition | none |
| Built from | agg_kitchen_daily, stg_ops__monthly_targets |

## Columns
| Column | Type | Meaning |
|---|---|---|
| month | date | First day of the month |
| kitchen_id | varchar | Kitchen the target is for |
| platform | varchar | Ordering platform the target is for |
| orders | number | Orders placed from the first day of the month to the as-of |
| net_revenue | number(38, 2) | Net amount of completed orders from the first day of the month to the as-of |
| target_orders | number | Orders the operations team plans for the full month |
| target_net_revenue | number(38, 2) | Net revenue the operations team plans for the full month |
| days_elapsed | number | Days of the month up to the as-of, or all of them once the month is over |
| days_in_month | number | Days in the month |

## Query pattern
```sql
select kitchen_id, sum(net_revenue) as net_revenue, sum(target_net_revenue * days_elapsed / days_in_month) as target_to_date
from gold.agg_kitchen_target_monthly
where month = $month
group by kitchen_id
```

## Metrics
- [Revenue against target](../metrics/revenue_vs_target.md)
