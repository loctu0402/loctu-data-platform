---
gotcha: orders-are-synthetic-prices-are-real
area: market
applies_to: [agg_demand_factors_daily]
description: The orders are generated and the outside factors come from real feeds, so no relationship between them means anything.
---

# The orders are synthetic and the prices are real

## The trap
Reading a relationship between orders and rain, a holiday or a price out of `agg_demand_factors_daily`, and presenting it as a finding.

## Why it happens
The columns sit side by side on the same day, which looks like data made for that question. The orders come from a generator that knows nothing of the weather, the holidays or the prices, so a pattern between them is chance.

## Do this instead
Use the table to show the outside factors of a day beside its orders. When someone asks what drives demand, say that this data cannot answer it.

## Detection
An answer that uses words such as "because of the rain" or "orders fall when the dollar rises" and cites this table.
