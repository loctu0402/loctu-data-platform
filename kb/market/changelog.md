# Market changelog

## Kitchen demand beside outside factors, 28 December 2026
**Type:** refactor. **Affects:** [agg_demand_factors_daily](tables/agg_demand_factors_daily.md).

The table is new. It holds the orders and net revenue of all kitchens for each day, beside the public holiday, the weather, the dollar rate and the prices of oil and gold. No published number moved, because the table has not been built on Snowflake yet. The outside data is loaded after the move to Snowflake. Until then every price and weather column is null, and no day is a holiday.
