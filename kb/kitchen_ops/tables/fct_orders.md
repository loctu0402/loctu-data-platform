---
table: fct_orders
area: kitchen_ops
description: One row per kitchen order with its delivery outcome, merged daily by order id over the as-of day and the three days before it.
load_sources: [kitchen_orders, kitchen_deliveries]
---

# fct_orders

## Description
One row is one order placed with a kitchen, with its delivery outcome when it completed. It feeds `agg_kitchen_daily` and the analytics agent. The model is incremental: each run merges the as-of day and the three days before it again, so late deliveries update their orders. Delivery fields are null for cancelled orders. `customer_phone` is personal data and is in no other gold table. To count or join customers, read `customer_key`.

A merge never deletes, so an order that is deleted in the source stays here. The source does not delete orders today. If it ever does, the test `assert_staging_orders_match_fact` names the day. The repair is a run with `--full-refresh --select fct_orders+` and the latest as-of. It rebuilds this table and every table after it. A refresh of this table alone is not enough, because `agg_kitchen_daily` keeps its rows for days before its window. The same run repairs any other change that is older than the window.

## Essentials
| | |
|---|---|
| Primary key | order_id |
| Answers | Order-level detail such as brand, courier type, rating, preparation and delivery minutes. Certified metrics read `agg_kitchen_daily` instead; this table is for drilling into the orders behind them. |
| Partition | none; filter on order_date, so that Snowflake skips the blocks of other days |
| Built from | int_kitchen__orders_enriched |

## Columns
| Column | Type | Meaning |
|---|---|---|
| order_id | varchar | Order identifier |
| kitchen_id | varchar | Kitchen that prepared the order |
| brand | varchar | Virtual brand the order was placed under |
| platform | varchar | own_app, aggregator_a or aggregator_b |
| ordered_at | timestamp_tz | Order time in UTC |
| order_date | date | Local business day of the order in Asia/Ho_Chi_Minh |
| customer_phone | varchar | Phone number of the customer, personal data. The PII reader and the two build roles read it in full, and every other role sees stars and the last three digits. Null when only the history has the order |
| customer_key | varchar | Salted hash of customer_phone, to count and join customers without the phone |
| net_amount | number(38, 9) | Subtotal minus discount |
| is_completed | boolean | True when the order was delivered, false when cancelled |
| courier_type | varchar | fleet or third_party, null for cancelled orders |
| rating | number | Customer rating from 1 to 5, null when not rated |
| prep_minutes | float | Minutes from order to courier pickup |
| delivery_minutes | float | Minutes from order to drop-off |
| is_on_time | boolean | Completed and dropped off within the on-time window from the order time. Null while a completed order waits for its delivery, so `not is_on_time` skips it |

## Query pattern
```sql
select order_id, kitchen_id, platform, courier_type, delivery_minutes, is_on_time
from gold.fct_orders
where order_date = $day and is_completed and not is_on_time
order by delivery_minutes desc
```

## Metrics
No certified metric reads this table directly. It is the order grain behind [agg_kitchen_daily](agg_kitchen_daily.md) and its five metrics.
