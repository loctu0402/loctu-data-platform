---
area: market
owners: ["@loctu0402"]
description: Daily kitchen orders and net revenue beside public holidays, weather, the dollar rate, oil and gold.
---

# Market

## Scope
This area puts each day of the kitchens beside what happened outside them: public holidays in Viet Nam, the weather in Ho Chi Minh City, the price of the US dollar in dong, and the prices of Brent oil and gold. One gold model holds it, `agg_demand_factors_daily`. The oil and gold columns stay null until those feeds are built. An analyst reads the table to see the outside factors of a day. The orders are synthetic and the factors are real, so the table shows how such data is joined and explains nothing about demand.

## Metrics
The area has no certified metric. Orders are certified in [kitchen operations](../kitchen_ops/metrics/orders.md).

## Tables
| Table | One row is |
|---|---|
| [agg_demand_factors_daily](tables/agg_demand_factors_daily.md) | One day with the orders of all kitchens and the outside factors of the day |

## Gotchas
| Gotcha | Applies to |
|---|---|
| [The orders are synthetic and the prices are real](gotchas/orders-are-synthetic-prices-are-real.md) | agg_demand_factors_daily |
| [A day without a published price shows the last one before it](gotchas/prices-are-carried-over-days-without-one.md) | agg_demand_factors_daily |

## Changelog
[changelog.md](changelog.md) records the changes of the table.

## Out of scope
The area cannot say whether rain or a price moved the orders, because the orders are generated without them. A public holiday is the exception: the generator lifts the orders on it. It holds no forecast, no price within a day, no weather outside Ho Chi Minh City and no orders by kitchen or platform. The last are in [kitchen operations](../kitchen_ops/index.md).
