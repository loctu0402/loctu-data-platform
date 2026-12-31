---
table: agg_savings_flow_daily
area: savings
description: One row per day per cut of transaction type, channel and segment, with 'all' rows, feeding dashboards and the agent.
load_sources: [wallet_transactions]
---

# agg_savings_flow_daily

## Description
One row is one day for one combination of transaction type, funding channel and customer segment. `GROUP BY CUBE` writes a row for every combination, and `'all'` in channel or segment marks the rolled-up value, so distinct accounts are counted at each cut instead of summed. Transaction type has no `'all'` row, because adding cash in to cash out has no meaning. Only successful cash in and cash out land here.

The last day is the as-of of the run. Each run deletes and inserts the as-of day and the three days before it. A day that has no successful cash in or cash out any more keeps its old rows after a rerun. A late or deleted transaction of an older day is repaired with a run of `--full-refresh --select util_calendar int_wallet__account_day+ agg_savings_flow_daily+` and the latest as-of. It rebuilds the calendar, the account days and every table that reads the transactions.

## Essentials
| | |
|---|---|
| Primary key | date_day, txn_type, channel, segment |
| Answers | Cash in or cash out amount, transaction count and distinct accounts for any channel and segment cut, on a day or summed over days for amounts. Not answerable here: interest, balances, or distinct accounts over more than one day. |
| Partition | none; filter on date_day |
| Built from | stg_wallet__transactions, stg_wallet__accounts |

## Columns
| Column | Type | Meaning |
|---|---|---|
| date_day | date | Local business day of the transaction |
| txn_type | varchar | cash_in or cash_out |
| channel | varchar | Funding channel, or 'all' for every channel |
| segment | varchar | Customer segment, or 'all' for every segment |
| amount | number(38, 2) | Successful amount moved on the cut |
| txn_count | number | Successful transactions on the cut |
| accounts | number | Distinct accounts that moved money on the cut that day |

## Query pattern
```sql
select channel, amount, accounts
from gold.agg_savings_flow_daily
where date_day = $day and txn_type = 'cash_in' and segment = 'all' and channel != 'all'
order by amount desc
```

## Metrics
- [Flow by channel](../metrics/flow_by_channel.md)
