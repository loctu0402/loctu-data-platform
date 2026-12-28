---
metric: net_revenue
area: kitchen_ops
label: Net revenue
synonyms: [kitchen revenue, revenue, net sales]
model: agg_kitchen_daily
type: additive
numerator: sum(net_revenue)
denominator: null
filters: ["kitchen_id = 'all'", "platform = 'all'"]
columns: [date_day, kitchen_id, platform, net_revenue]
grain: date_day x kitchen_id x platform
period: sum the days of the period
unit: currency
serve: semantic
---

# Net revenue

## Definition
Net revenue is the subtotal minus the discount of completed orders, on the local day the customer ordered. Cancelled orders bring none, and no food, packaging or courier cost is taken off, so it is not margin.

## Formula
The numerator is the sum of `net_revenue` over the days asked, on the row of the kitchen and platform cut asked. There is no denominator.

```sql
sum(net_revenue)
```

The default answer covers every kitchen and platform: `kitchen_id = 'all'` and `platform = 'all'`. Replace `'all'` with a value to slice.

## Grain and period
One row is one day for one combination of kitchen and platform, where `'all'` marks the rolled-up value. Net revenue adds up across days.

## Source contract
| Column | Role |
|---|---|
| date_day | period |
| kitchen_id | filter |
| platform | filter |
| net_revenue | numerator |

## Gotchas
- [Read one cube row per cut](../gotchas/read-one-cube-row-per-cut.md)

## Example
How much net revenue did each kitchen bring in a given month?

```sql
select kitchen_id, sum(net_revenue) as net_revenue
from gold.agg_kitchen_daily
where platform = 'all' and kitchen_id != 'all'
  and date_day between $start_date and $end_date
group by kitchen_id
```
