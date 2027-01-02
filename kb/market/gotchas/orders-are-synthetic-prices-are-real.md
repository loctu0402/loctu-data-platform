---
gotcha: orders-are-synthetic-prices-are-real
area: market
applies_to: [agg_demand_factors_daily]
description: The orders are generated with a lift on public holidays and nothing else from outside, so no relationship between orders and the weather or a price means anything.
---

# The orders are synthetic and the prices are real

## The trap
Reading a relationship between orders and rain or a price out of `agg_demand_factors_daily`, and presenting it as a finding.

## Why it happens
The columns sit side by side on the same day, which looks like data made for that question. The orders come from a generator that lifts them on a public holiday and knows nothing of the weather or the prices, so a pattern between orders and those two is chance.

## Do this instead
Use the table to show the outside factors of a day beside its orders. When someone asks what drives demand, say that public holidays are the one outside factor this data can show, and that it cannot answer for the weather or the prices.

## Detection
An answer that uses words such as "because of the rain" or "orders fall when the dollar rises" and cites this table.
