# Market changelog

## Kitchen demand beside outside factors, 28 December 2026
**Type:** refactor. **Affects:** [agg_demand_factors_daily](tables/agg_demand_factors_daily.md).

The table is new. It holds the orders and net revenue of all kitchens for each day, beside the public holiday, the weather, the dollar rate and the prices of oil and gold. No published number moved, because the table has not been built on Snowflake yet. The outside data is loaded after the move to Snowflake. Until then every price and weather column is null, and no day is a holiday.

## Two rows of one key in one load, 29 December 2026
**Type:** refactor. **Affects:** [agg_demand_factors_daily](tables/agg_demand_factors_daily.md).

When one load brought the same key twice with the same load time, staging kept either row. It now keeps the row of the later file. The sample files hold no key twice in one load, so no published number moved. The descriptions of the gold tables and columns also become comments in the warehouse, which changes no value.

## Load sources on the table pages, 31 December 2026
**Type:** refactor. **Affects:** [agg_demand_factors_daily](tables/agg_demand_factors_daily.md).

The page of the table names the load source behind its columns, so a reader can look up in [data health](../data_health/index.md) whether it arrived in full. Here it is the feed `kitchen_orders`. The dbt project gained the variable `short_load_share`, which no table of this area reads. No published number moved.

## Week, quarter and payday in the date dimension, 2 January 2027
**Type:** refactor. **Affects:** [agg_demand_factors_daily](tables/agg_demand_factors_daily.md).

`dim_date`, which this table reads for the holiday of a day, gains `week_start`, `quarter_start` and `is_payday`. The table reads none of the three, so none of its columns and none of its numbers moved.
