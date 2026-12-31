---
name: ask-for-a-number
description: Answer a question about the kitchens with one number from the semantic views, such as orders, net revenue, on-time delivery or progress against target. Use for "how much", "how many", "what share" and "are we on target".
---

1. Read `${CLAUDE_PLUGIN_ROOT}/references/glossary.md`. It is the only source of definitions. Find the metric by its title or a synonym, and read its whole section and the rules at the end of the file. The semantic views stand in place of the `gold` tables they name, and the glossary in place of the metric atoms.
2. If no metric fits, or a rule refuses the question, say what is missing, send the person to an analyst and stop. Do not answer with a metric that is only close, and do not build a new one from columns.
3. If the question names no period, ask for one.
4. Find the day the data runs through, which is the last day with orders. The calendar goes on after it:
   ```sql
   select dim_date.date_day, agg(agg_kitchen_daily.orders) as orders
   from ANALYTICS.SEMANTIC.KITCHEN_REVENUE group by dim_date.date_day
   having agg(agg_kitchen_daily.orders) > 0 order by dim_date.date_day desc limit 1
   ```
5. Read load health for the period, for the load sources the glossary gives for the metric:
   ```sql
   select dim_date.date_day, dim_date.is_holiday, agg_load_health_daily.load_source, agg_load_health_daily.load_status,
     agg_load_health_daily.first_day, agg(agg_load_health_daily.days_not_ok) as days_not_ok
   from ANALYTICS.SEMANTIC.LOAD_HEALTH
   where dim_date.date_day between date '2026-12-01' and date '2026-12-07' and agg_load_health_daily.load_source in ('kitchen_orders', 'kitchen_deliveries')
   group by dim_date.date_day, dim_date.is_holiday, agg_load_health_daily.load_source, agg_load_health_daily.load_status, agg_load_health_daily.first_day
   ```
   `short` and `missing` mark the days to name. A day without a row was not measured. A kitchen partner may not read this view: give the number and say that load health could not be checked.
6. Read the number with the `run_sql` tool, from the view the glossary names for the metric. Put the name the glossary gives inside `agg()`, and filter on `dim_date.date_day`:
   ```sql
   select dim_kitchen.kitchen_id, agg(agg_kitchen_daily.net_revenue) as net_revenue
   from ANALYTICS.SEMANTIC.KITCHEN_REVENUE
   where dim_date.date_day between date '2026-12-01' and date '2026-12-07' group by dim_kitchen.kitchen_id
   ```
   - The view leaves out the `'all'` rows and does the sums. Where the glossary says to filter on `'all'`, add no filter.
   - `platform` exists twice. Use the one of the metric's own table, such as `agg_kitchen_daily.platform`.
   - Read orders by `dim_kitchen.kitchen_id` for the same period, to see which kitchens the number covers. A role may see only some.
   - Revenue against target has one row per month. Filter it on `dim_date.month_start`, never on a range of days.
7. If the tool is missing or refuses the query for the number, say so and give no number.

## Reply

Two or three sentences: the metric and its number, the period, the kitchens it covers, the denominator if it is a rate, the day the data runs through, the tables of the view you read, such as `agg_kitchen_daily`, and the filters you applied. Add a sentence for every short or missing day, with its source: the number may be understated. Say when that day is a public holiday, and when the period starts before the first day of a source, say from which day the data exists. Add a sentence when a trap in the glossary applies, for example that the last days can still change.
