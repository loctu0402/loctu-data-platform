# Kitchen operations changelog

The synthetic sources follow a committed story with fixed dates in `ingestion/story.yml`.

## Public holidays lift orders
**Type:** volatile-date. **Affects:** [orders](metrics/orders.md), [net revenue](metrics/net_revenue.md), [agg_kitchen_daily](tables/agg_kitchen_daily.md).

Orders rise by about half on a public holiday in Viet Nam: 31 August to 2 September 2026, 24 November 2026, 1 January 2027 and the Lunar New Year days of 4 to 10 February 2027. A week that holds one is not like the week before it, so name the holiday when you compare them. [dim_date](tables/dim_date.md) marks these days once the holiday feed is loaded.

## Kitchens of different size, and orders that grow
**Type:** volatile-date. **Affects:** [orders](metrics/orders.md), [net revenue](metrics/net_revenue.md), [revenue against target](metrics/revenue_vs_target.md), [agg_kitchen_daily](tables/agg_kitchen_daily.md), [fct_orders](tables/fct_orders.md).

The kitchens differ in size: K01 takes about twice the orders of K05, and each of K01 to K04 sells most of a different brand. Orders per kitchen also grow by about a fifth from June 2026 to February 2027, while a target follows the size of its kitchen and not the growth. So compare a kitchen with its own past or its own target, and expect revenue against target to rise through the months.

## Week, quarter and payday in the date dimension, 2 January 2027
**Type:** refactor. **Affects:** [dim_date](tables/dim_date.md).

`dim_date` gains `week_start`, `quarter_start` and `is_payday`. A week runs from Monday to Sunday, a quarter is a calendar quarter, and a payday is day 1 to 3, 15 or 16 of a month, when deposits into the savings wallet rise. No certified metric reads them, and no published number moved, because the table has not been built on Snowflake yet.

## Targets are read from the sheet as typed, 2 January 2027
**Type:** refactor. **Affects:** [revenue against target](metrics/revenue_vs_target.md), [agg_kitchen_target_monthly](tables/agg_kitchen_target_monthly.md).

The targets tab is typed by people, and raw now keeps each cell as text. Staging reads a date in either of two forms, a number with separators or as an exponent, and a platform in any spelling of its name, and it leaves out a blank row. A cell it cannot read fails a test before the table is built. No metric changes its definition, and no published number moved, because these tables have not been built on Snowflake yet.

## Own courier fleet, 5 October 2026
**Type:** operations-change. **Affects:** [delivery time](metrics/delivery_time.md), [on-time delivery rate](metrics/on_time_rate.md), [fct_orders](tables/fct_orders.md).

Deliveries moved from third-party couriers to an own fleet. Ride time fell by about a fifth, so delivery time dropped and the on-time rate rose from that day. A comparison across this date measures the fleet switch, not kitchen performance, so split the period at the switch.

## Fifth kitchen opens, 21 July 2026
**Type:** volatile-date. **Affects:** [orders](metrics/orders.md), [agg_kitchen_daily](tables/agg_kitchen_daily.md).

Kitchen K05 started taking orders, which lifted total orders by about a quarter. Compare kitchens over days when all of them were open, and read growth in total orders against the number of open kitchens.

## Kitchen staging keeps one row per key, 28 December 2026
**Type:** refactor. **Affects:** [fct_orders](tables/fct_orders.md), [agg_kitchen_daily](tables/agg_kitchen_daily.md).

`fct_orders` and `agg_kitchen_daily` now get their orders and deliveries from the synced kitchen tables together with the history of the old warehouse. Staging keeps one row per key. The synced row wins over the history, and a row deleted in the source is left out. No metric changes its definition, and no published number moved, because these tables have not been built on Snowflake yet.

## Orders are merged by order id, 28 December 2026
**Type:** refactor. **Affects:** [fct_orders](tables/fct_orders.md), [agg_kitchen_daily](tables/agg_kitchen_daily.md).

`fct_orders` now counts its window back from the as-of date of the run: the as-of day and the three days before it. Before, it counted from its own latest day. No order after the as-of is read. The table gains `customer_phone`, which is personal data, and `customer_key`, its salted hash. No metric changes its definition, and no published number moved, because these tables have not been built on Snowflake yet.

## Kitchen and date dimensions, and orders against target, 28 December 2026
**Type:** refactor. **Affects:** [agg_kitchen_daily](tables/agg_kitchen_daily.md), [agg_kitchen_target_monthly](tables/agg_kitchen_target_monthly.md), [dim_kitchen](tables/dim_kitchen.md), [dim_date](tables/dim_date.md).

Three tables are new: `dim_kitchen`, `dim_date` and `agg_kitchen_target_monthly`, which puts the orders and net revenue of a month beside the targets of the operations team. `agg_kitchen_daily` stops at the as-of date of the run, so a day that is still running is left out. Each run writes the as-of day and the three days before it again, and leaves older days as they are. No metric changes its definition, and no published number moved, because these tables have not been built on Snowflake yet.

## Public holidays in the date dimension, 28 December 2026
**Type:** refactor. **Affects:** [dim_date](tables/dim_date.md).

`is_holiday` and `holiday_name` now come from the public holiday feed, where they were false and null on every day. The feed is loaded after the move to Snowflake, so both columns stay as they were until then. No certified metric reads them, and no published number moved, because the table has not been built on Snowflake yet.

## Net revenue and revenue against target are certified metrics, 28 December 2026
**Type:** refactor. **Affects:** [net revenue](metrics/net_revenue.md), [agg_kitchen_daily](tables/agg_kitchen_daily.md), [revenue against target](metrics/revenue_vs_target.md), [agg_kitchen_target_monthly](tables/agg_kitchen_target_monthly.md).

`net_revenue` sums the subtotal minus the discount of completed orders. `revenue_vs_target` divides the net revenue of a month by the part of its target that is due by the as-of. Before, a question about revenue or its target went to an analyst. The tables did not change and no published number moved.

## Two rows of one key in one load, 29 December 2026
**Type:** refactor. **Affects:** [agg_kitchen_daily](tables/agg_kitchen_daily.md), [agg_kitchen_target_monthly](tables/agg_kitchen_target_monthly.md), [dim_date](tables/dim_date.md), [dim_kitchen](tables/dim_kitchen.md), [fct_orders](tables/fct_orders.md).

When one load brought the same key twice with the same load time, staging kept either row. It now keeps the row of the later file. The sample files hold no key twice in one load, so no published number moved. The descriptions of the gold tables and columns also become comments in the warehouse, which changes no value.

## Load sources on the table pages, 31 December 2026
**Type:** refactor. **Affects:** [agg_kitchen_daily](tables/agg_kitchen_daily.md), [agg_kitchen_target_monthly](tables/agg_kitchen_target_monthly.md), [dim_date](tables/dim_date.md), [dim_kitchen](tables/dim_kitchen.md), [fct_orders](tables/fct_orders.md).

The page of each table names the load sources behind its columns, so a reader can look up in [data health](../data_health/index.md) whether they arrived in full. In this area they are the feeds `kitchen_orders` and `kitchen_deliveries`. The two dimensions say `none`, because no daily feed fills them, and `agg_kitchen_target_monthly` names the orders alone, because it holds no delivery number. The dbt project gained the variable `short_load_share`, which no table of this area reads. No published number moved.
