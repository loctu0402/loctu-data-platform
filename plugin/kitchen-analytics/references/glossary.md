# Glossary

Generated from the knowledge base by `make glossary`. Do not edit it by hand.

## Short and missing days

Semantic view: `ANALYTICS.SEMANTIC.LOAD_HEALTH`

Name in the view: `agg_load_health_daily.days_not_ok`

Load sources: kitchen_orders, kitchen_deliveries, wallet_transactions, app_events

Synonyms: load health, incomplete days, short loads, missing loads

Definition: Short and missing days counts the days on which a source brought less than half of its typical rows, or none at all, once for each source. It counts from the first day of the source, so the time before a source existed is not missing. It does not say why a day is short, and it does not look at the amounts in the rows.

Formula: The numerator is the sum of `days_not_ok` over the days and sources asked. There is no denominator.

To name the days, list the rows whose `load_status` is not `ok`.

### One day counts once for each source

#### The trap
Adding `days_not_ok` over every source and reading the sum as a number of calendar days. One bad night that hit all four sources reads as four days.

#### Why it happens
The table has one row per day and source, and the column adds up across both.

#### Do this instead
Filter on the sources behind the table you read, and list each day with its source. For a count of days, keep one source.

#### Detection
The sum is larger than the number of days in the period, or the same day is listed more than once.

## Net revenue

Semantic view: `ANALYTICS.SEMANTIC.KITCHEN_REVENUE`

Name in the view: `agg_kitchen_daily.net_revenue`

Load sources: kitchen_orders, kitchen_deliveries

Synonyms: kitchen revenue, revenue, net sales

Definition: Net revenue is the subtotal minus the discount of completed orders, on the local day the customer ordered. Cancelled orders bring none, and no food, packaging or courier cost is taken off, so it is not margin.

Formula: The numerator is the sum of `net_revenue` over the days asked, on the row of the kitchen and platform cut asked. There is no denominator.

The default answer covers every kitchen and platform: `kitchen_id = 'all'` and `platform = 'all'`. Replace `'all'` with a value to slice.

### Read one cube row per cut

#### The trap
Summing `orders` over the kitchen rows of a day with the platform pinned to `'all'` returns twice the total, because the kitchen `'all'` row sits next to the kitchen rows, and summing every row of a day returns four times the total.

#### Why it happens
The table looks like an ordinary daily aggregate by kitchen and platform. The rolled-up rows written by `GROUP BY CUBE` are only visible as the value `'all'`.

#### Do this instead
Pin every dimension you are not slicing by to `'all'`. To compare kitchens, keep `platform = 'all'` and exclude `kitchen_id = 'all'`; to compare platforms, do the opposite.

#### Detection
The `'all'` and `'all'` row of a day must equal `count(*)` of `fct_orders` on that order date. A query result above it means rows were added together.

## On-time delivery rate

Semantic view: `ANALYTICS.SEMANTIC.KITCHEN_REVENUE`

Name in the view: `agg_kitchen_daily.on_time_rate`

Load sources: kitchen_orders, kitchen_deliveries

Synonyms: on-time delivery, delivery sla, on time

Definition: The on-time delivery rate is the share of completed orders dropped off within 35 minutes of the order time. The clock starts when the customer orders, not when the courier picks up, and cancelled orders are outside both sides of the ratio.

Formula: The numerator is completed orders delivered within the on-time window, summed. The denominator is completed orders, summed over the same rows. The 35-minute window is the dbt variable `on_time_minutes`.

### Read one cube row per cut

#### The trap
Summing `orders` over the kitchen rows of a day with the platform pinned to `'all'` returns twice the total, because the kitchen `'all'` row sits next to the kitchen rows, and summing every row of a day returns four times the total.

#### Why it happens
The table looks like an ordinary daily aggregate by kitchen and platform. The rolled-up rows written by `GROUP BY CUBE` are only visible as the value `'all'`.

#### Do this instead
Pin every dimension you are not slicing by to `'all'`. To compare kitchens, keep `platform = 'all'` and exclude `kitchen_id = 'all'`; to compare platforms, do the opposite.

#### Detection
The `'all'` and `'all'` row of a day must equal `count(*)` of `fct_orders` on that order date. A query result above it means rows were added together.

### Rates are ratios of sums

#### The trap
Averaging seven daily on-time rates, or the rates of five kitchens, gives a quiet day or a small kitchen the same weight as a busy one.

#### Why it happens
A daily rate is easy to compute per row, and `avg()` over a column of rates looks like the obvious roll-up. The table helps by storing only numerators and denominators, but a query can still divide first and average after.

#### Do this instead
Sum the numerator and the denominator over every row in scope, then divide once, with `nullif(..., 0)` around the denominator so an empty period gives null and not an error. The same holds for delivery time, whose numerator is the stored minute total.

#### Detection
Recompute the rate from `fct_orders` with `sum(case when ... then 1 else 0 end)` over the same orders. A different answer means rates were averaged.

### The latest day and the three before it can still change

#### The trap
Quoting yesterday's on-time rate or delivery time as final, then finding a different number in the same table a day later.

#### Why it happens
`fct_orders` is incremental. Each run merges the as-of day and the three days before it again, so that deliveries confirmed late update their orders, and `agg_kitchen_daily` writes the same days again from it. A completed order whose delivery has not arrived yet already counts in `completed_orders`, so the on-time rate and the delivery time of the last days read low until the delivery arrives.

#### Do this instead
Say that the latest day and the three days before it are provisional when an answer covers them. For a trend or a target check, end the period four days before the latest day.

#### Detection
Compare the same day's `on_time_orders` across two consecutive runs. A change on the latest day or the three days before it is expected; a change on an older day is a pipeline problem.

## Orders

Semantic view: `ANALYTICS.SEMANTIC.KITCHEN_REVENUE`

Name in the view: `agg_kitchen_daily.orders`

Load sources: kitchen_orders, kitchen_deliveries

Synonyms: order volume, orders placed, order count

Definition: Orders counts every order placed with a kitchen on its local order day, whether it was completed or cancelled. Completed orders alone are the denominator of the delivery metrics, not this metric.

Formula: The numerator is the sum of `orders` over the days asked, on the row of the kitchen and platform cut asked. There is no denominator.

The default answer covers every kitchen and platform: `kitchen_id = 'all'` and `platform = 'all'`. Replace `'all'` with a value to slice.

### Read one cube row per cut

#### The trap
Summing `orders` over the kitchen rows of a day with the platform pinned to `'all'` returns twice the total, because the kitchen `'all'` row sits next to the kitchen rows, and summing every row of a day returns four times the total.

#### Why it happens
The table looks like an ordinary daily aggregate by kitchen and platform. The rolled-up rows written by `GROUP BY CUBE` are only visible as the value `'all'`.

#### Do this instead
Pin every dimension you are not slicing by to `'all'`. To compare kitchens, keep `platform = 'all'` and exclude `kitchen_id = 'all'`; to compare platforms, do the opposite.

#### Detection
The `'all'` and `'all'` row of a day must equal `count(*)` of `fct_orders` on that order date. A query result above it means rows were added together.

## Revenue against target

Semantic view: `ANALYTICS.SEMANTIC.KITCHEN_REVENUE`

Name in the view: `agg_kitchen_target_monthly.revenue_vs_target`

Load sources: kitchen_orders

Synonyms: target attainment, revenue attainment, progress to target

Definition: Revenue against target is the net revenue of a month over the part of its target that is due by the as-of. At 1 the kitchens are exactly on target. The target is spread evenly over the days of the month, so a month that starts on a weekend runs ahead of its target in the first days. A kitchen without a target in a month is in neither side.

Formula: The numerator is net revenue, summed. The denominator is the monthly target times the days elapsed over the days in the month, summed over the same rows. For a month that is over, the whole target counts.

### Rates are ratios of sums

#### The trap
Averaging seven daily on-time rates, or the rates of five kitchens, gives a quiet day or a small kitchen the same weight as a busy one.

#### Why it happens
A daily rate is easy to compute per row, and `avg()` over a column of rates looks like the obvious roll-up. The table helps by storing only numerators and denominators, but a query can still divide first and average after.

#### Do this instead
Sum the numerator and the denominator over every row in scope, then divide once, with `nullif(..., 0)` around the denominator so an empty period gives null and not an error. The same holds for delivery time, whose numerator is the stored minute total.

#### Detection
Recompute the rate from `fct_orders` with `sum(case when ... then 1 else 0 end)` over the same orders. A different answer means rates were averaged.

## Answering and refusal rules

These are the rules of the knowledge base, word for word. For a reader of this plugin, the semantic views stand in place of the `gold` tables, the sections above in place of the metric atoms, and a rule about a table, an `'all'` row or a folder that none of them holds does not apply.

1. Answer only from the `gold` tables and only with a metric that has an atom in an area's `metrics/` folder. If the question needs anything else, say so and hand it to an analyst.
2. Build the query from the metric atom: its model, numerator, denominator, filters and period rule, and every gotcha it links.
3. Every answer names the metric, the period, the denominator for any rate, the date the data runs through, the tables it read and the filters it applied.
4. Balance and funded accounts are end-of-day snapshots. For a week or a month, read the last day; never sum them.
5. Rates come from summed numerators over summed denominators. Never average a daily rate.
6. `agg_savings_flow_daily` and `agg_kitchen_daily` hold one row per cut. Filter `'all'` for the dimensions you are not slicing by, and never add up `accounts` across rows.
7. Dates are local business days in Asia/Ho_Chi_Minh. "Yesterday" is the latest `date_day`.
8. When the latest day is missing, say the data is late. Do not answer from an older day without saying so.
9. Never read `evals/`. The golden cases hold the expected answers, so an answer taken from them proves nothing.
10. Before you give a number, read load health in `agg_load_health_daily`, for the period of the number and the load sources of the table it reads. Name every short or missing day with its source and say that the number may be understated. Say when such a day is a public holiday, because a low count can then be real. When the period starts before the first day of a source, say from which day the data exists. A balance and a count of funded accounts carry every day before them, so for those the period starts on the first day of the source. A day up to the latest `date_day` without a row in load health was not measured: say so, and say so too when you cannot read load health. A table whose load sources are `none` needs no check.
