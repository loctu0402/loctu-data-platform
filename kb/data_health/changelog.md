# Data health changelog

## Load health of each day and source, 31 December 2026
**Type:** refactor. **Affects:** [agg_load_health_daily](tables/agg_load_health_daily.md), [short and missing days](metrics/days_not_ok.md).

The table is new. For each day and each of the four daily feeds it holds the number of rows, the typical number and a verdict: ok, short or missing. The share below which a day is short is the variable `short_load_share` of the dbt project, 0.5 by default. No published number moved, because no other table reads this one.

## Week, quarter and payday in the date dimension, 2 January 2027
**Type:** refactor. **Affects:** [agg_load_health_daily](tables/agg_load_health_daily.md).

`dim_date`, which this table reads for the days and their holidays, gains `week_start`, `quarter_start` and `is_payday`. The table reads none of the three, so none of its columns and none of its numbers moved.
