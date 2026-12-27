---
area: kitchen_ops
owners: ["@loctu0402"]
description: Cloud-kitchen order volume, delivery speed, on-time delivery, cancellations, and net revenue with its target, by kitchen and platform.
---

# Kitchen operations

## Scope
The business runs five cloud kitchens that take orders through its own app and two aggregator platforms. This area answers how many orders the kitchens took, how fast and how reliably they delivered, how many orders were cancelled, how much net revenue they brought in and how that stands against its target, for any kitchen and platform. The operations team asks these questions, and the daily report and the analytics agent answer them from `fct_orders`, `agg_kitchen_daily` and `agg_kitchen_target_monthly`, which puts each month beside its targets. Two dimensions describe the kitchens and the days.

## Metrics
| Metric | What it answers | Model |
|---|---|---|
| [Orders](metrics/orders.md) | How many orders were placed, completed or cancelled | agg_kitchen_daily |
| [On-time delivery rate](metrics/on_time_rate.md) | Share of completed orders delivered within 35 minutes | agg_kitchen_daily |
| [Cancellation rate](metrics/cancel_rate.md) | Share of orders that were cancelled | agg_kitchen_daily |
| [Delivery time](metrics/delivery_time.md) | Average minutes from order to drop-off | agg_kitchen_daily |
| [Net revenue](metrics/net_revenue.md) | Subtotal minus discount of completed orders | agg_kitchen_daily |
| [Revenue against target](metrics/revenue_vs_target.md) | Net revenue over the part of the monthly target that is due | agg_kitchen_target_monthly |

## Tables
| Table | One row is |
|---|---|
| [fct_orders](tables/fct_orders.md) | One kitchen order with its delivery outcome |
| [agg_kitchen_daily](tables/agg_kitchen_daily.md) | One day for one cut of kitchen and platform |
| [agg_kitchen_target_monthly](tables/agg_kitchen_target_monthly.md) | One month for one kitchen and platform, beside its targets |
| [dim_kitchen](tables/dim_kitchen.md) | One kitchen |
| [dim_date](tables/dim_date.md) | One calendar day |

## Gotchas
| Gotcha | Applies to |
|---|---|
| [Read one cube row per cut](gotchas/read-one-cube-row-per-cut.md) | orders, on_time_rate, cancel_rate, delivery_time, net_revenue, agg_kitchen_daily |
| [Rates are ratios of sums](gotchas/rates-are-ratios-of-sums.md) | on_time_rate, cancel_rate, delivery_time, revenue_vs_target |
| [The latest day and the three before it can still change](gotchas/recent-days-can-restate.md) | fct_orders, agg_kitchen_daily, on_time_rate, delivery_time |

## Changelog
[changelog.md](changelog.md) records the two events that move these numbers, the switch to an own courier fleet and the opening of the fifth kitchen, and the changes of the tables behind them.

## Out of scope
The area holds net revenue but no food, packaging or courier cost, so it cannot answer margin or profit. Orders carry the courier type, not the courier, so questions about individual couriers go to an analyst. Ratings exist in the gold tables but are not a certified metric yet.
