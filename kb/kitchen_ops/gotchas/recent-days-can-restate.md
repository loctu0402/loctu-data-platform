---
gotcha: recent-days-can-restate
area: kitchen_ops
applies_to: [fct_orders, agg_kitchen_daily, on_time_rate, delivery_time]
description: fct_orders merges the as-of day and the three days before it again on every run, so their delivery numbers can still move.
---

# The latest day and the three before it can still change

## The trap
Quoting yesterday's on-time rate or delivery time as final, then finding a different number in the same table a day later.

## Why it happens
`fct_orders` is incremental. Each run merges the as-of day and the three days before it again, so that deliveries confirmed late update their orders, and `agg_kitchen_daily` writes the same days again from it. A completed order whose delivery has not arrived yet already counts in `completed_orders`, so the on-time rate and the delivery time of the last days read low until the delivery arrives.

## Do this instead
Say that the latest day and the three days before it are provisional when an answer covers them. For a trend or a target check, end the period four days before the latest day.

## Detection
Compare the same day's `on_time_orders` across two consecutive runs. A change on the latest day or the three days before it is expected; a change on an older day is a pipeline problem.
