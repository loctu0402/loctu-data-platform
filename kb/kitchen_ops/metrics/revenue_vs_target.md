---
metric: revenue_vs_target
area: kitchen_ops
label: Revenue against target
synonyms: [target attainment, revenue attainment, progress to target]
model: agg_kitchen_target_monthly
type: ratio
numerator: sum(net_revenue)
denominator: sum(target_net_revenue * days_elapsed / days_in_month)
filters: []
columns: [month, kitchen_id, platform, net_revenue, target_net_revenue, days_elapsed, days_in_month]
grain: month x kitchen_id x platform
period: sum the numerator and the denominator over the months, then divide
unit: share
serve: semantic
---

# Revenue against target

## Definition
Revenue against target is the net revenue of a month over the part of its target that is due by the as-of. At 1 the kitchens are exactly on target. The target is spread evenly over the days of the month, so a month that starts on a weekend runs ahead of its target in the first days. A kitchen without a target in a month is in neither side.

## Formula
The numerator is net revenue, summed. The denominator is the monthly target times the days elapsed over the days in the month, summed over the same rows. For a month that is over, the whole target counts.

```sql
sum(net_revenue) / nullif(sum(target_net_revenue * days_elapsed / days_in_month), 0)
```

## Grain and period
One row is one month for one kitchen and one platform. There is no `'all'` row, so a total sums every row. A longer period sums both sides over its months, then divides once. The running month stands at the as-of of the last run, so the table cannot say how far the month had come on an earlier day.

## Source contract
| Column | Role |
|---|---|
| month | period |
| kitchen_id | filter |
| platform | filter |
| net_revenue | numerator |
| target_net_revenue | denominator |
| days_elapsed | denominator |
| days_in_month | denominator |

## Gotchas
- [Rates are ratios of sums](../gotchas/rates-are-ratios-of-sums.md)

## Example
Is kitchen K03 on target this month?

```sql
select sum(net_revenue) / nullif(sum(target_net_revenue * days_elapsed / days_in_month), 0) as revenue_vs_target
from gold.agg_kitchen_target_monthly
where kitchen_id = 'K03' and month = $month
```
