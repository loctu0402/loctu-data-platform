---
gotcha: prices-are-carried-over-days-without-one
area: market
applies_to: [agg_demand_factors_daily]
description: A day without a published price shows the last one from up to seven days before, so a repeated price is not a quiet market.
---

# A weekend price is the price of the last day before it

## The trap
Counting the days on which a price did not move, or averaging a price over calendar days, and taking the repeated values of a weekend for real ones.

## Why it happens
Each day has a price, so the table looks like a market that trades every day. A day without a published price takes the latest one from up to seven days before.

## Do this instead
Read the price of one day, or compare two days at least a week apart. For the days on which a price was published, ask an analyst, because the gold table does not mark them.

## Detection
The same price on a Friday, a Saturday and a Sunday. A null price means that nothing was published in the seven days before the day either.
