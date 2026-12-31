---
table: dim_kitchen
area: kitchen_ops
description: One row per kitchen with its city zone and opening date, to describe the kitchens in the other tables.
load_sources: none
---

# dim_kitchen

## Description
One row is one kitchen. Join it to a fact or an aggregate on `kitchen_id` to group kitchens by zone, or to see how long a kitchen has been open. A kitchen deleted in the source has no row.

## Essentials
| | |
|---|---|
| Primary key | kitchen_id |
| Answers | Which zone a kitchen serves and when it opened. Not answerable here: anything about its orders. |
| Partition | none |
| Built from | stg_kitchen__kitchens |

## Columns
| Column | Type | Meaning |
|---|---|---|
| kitchen_id | varchar | Kitchen identifier |
| city_zone | varchar | Zone of the city the kitchen serves |
| opened_on | date | Day the kitchen opened |

## Query pattern
```sql
select kitchen_id, city_zone, opened_on
from gold.dim_kitchen
order by opened_on
```

## Metrics
No metric reads this table. It describes the `kitchen_id` of [fct_orders](fct_orders.md), [agg_kitchen_daily](agg_kitchen_daily.md) and [agg_kitchen_target_monthly](agg_kitchen_target_monthly.md).
