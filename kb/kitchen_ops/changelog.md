# Kitchen operations changelog

The synthetic sources follow a committed story with fixed dates in `ingestion/story.yml`.

## Own courier fleet, 5 October 2026
**Type:** operations-change. **Affects:** [delivery time](metrics/delivery_time.md), [on-time delivery rate](metrics/on_time_rate.md), [fct_orders](tables/fct_orders.md).

Deliveries moved from third-party couriers to an own fleet. Ride time fell by about a fifth, so delivery time dropped and the on-time rate rose from that day. A comparison across this date measures the fleet switch, not kitchen performance, so split the period at the switch.

## Fifth kitchen opens, 21 July 2026
**Type:** volatile-date. **Affects:** [orders](metrics/orders.md), [agg_kitchen_daily](tables/agg_kitchen_daily.md).

Kitchen K05 started taking orders, which lifted total orders by about a quarter. Compare kitchens over days when all of them were open, and read growth in total orders against the number of open kitchens.

## Kitchen staging keeps one row per key, 28 December 2026
**Type:** refactor. **Affects:** [fct_orders](tables/fct_orders.md), [agg_kitchen_daily](tables/agg_kitchen_daily.md).

`fct_orders` and `agg_kitchen_daily` now get their orders and deliveries from the synced kitchen tables together with the history of the old warehouse. Staging keeps one row per key. The synced row wins over the history, and a row deleted in the source is left out. No metric changes its definition, and no published number moved, because these tables have not been built on Snowflake yet.
