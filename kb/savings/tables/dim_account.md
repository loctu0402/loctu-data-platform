---
table: dim_account
area: savings
description: One row per savings account with acquisition attributes and its latest lifecycle state, feeding dashboards.
load_sources: [wallet_transactions]
---

# dim_account

## Description
One row is one savings account: how and when it was acquired, when it was first funded, and its balance and lifecycle state on the as-of day of the run. The current columns describe that day only, so they cannot answer what an account looked like in the past. Each run builds the whole table again, with the accounts opened up to the as-of. The user behind an account appears only as `user_key`, a salted hash, because gold holds no raw person identifier.

## Essentials
| | |
|---|---|
| Primary key | account_id |
| Answers | Attributes of an account and its state on the as-of day, for slicing dashboards. Not answerable here: certified product metrics, which come from the daily facts. |
| Partition | none |
| Built from | stg_wallet__accounts, int_wallet__account_day |

## Columns
| Column | Type | Meaning |
|---|---|---|
| account_id | varchar | Savings account identifier |
| user_key | varchar | Salted hash of the app user who owns the account, to count and join users without the raw identifier |
| opened_date | date | Local business day the account was opened |
| acquisition_channel | varchar | Where the account was acquired: app_home, referral, campaign or partner_bank |
| segment | varchar | Customer segment: mass, affluent or student |
| first_funded_date | date | First day the account held at least 1 unit, null if never funded |
| current_balance | number(38, 2) | Balance at the end of the as-of day |
| current_state | varchar | Lifecycle state on the as-of day: new, retained, reactivated, churned or inactive |

## Query pattern
```sql
select
  acquisition_channel,
  count(*) as accounts,
  sum(case when current_state in ('new', 'retained', 'reactivated') then 1 else 0 end) as funded_now
from gold.dim_account
group by acquisition_channel
```

## Metrics
No certified metric reads this table. It backs dashboard slicing only.
