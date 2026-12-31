# Savings changelog

The synthetic sources follow a committed story with fixed dates in `ingestion/story.yml`.

## Interest rate cut, 20 October 2026
**Type:** ratio-change. **Affects:** [balance](metrics/balance.md), [net flow](metrics/net_flow.md), [fct_savings_daily](tables/fct_savings_daily.md).

The annual rate fell from 4.5% to 3.8%. Withdrawals ran at about two and a half times their usual rate for the next three weeks, so net flow turned weaker and the balance grew more slowly. A comparison that crosses this date should use the expected-value band of the daily report, not a plain week-on-week change.

## Acquisition campaign, 9 to 15 November 2026
**Type:** volatile-date. **Affects:** [funded accounts](metrics/funded_accounts.md), [account churn](metrics/account_churn.md), [dim_account](tables/dim_account.md).

A seven-day campaign tripled new accounts. Funded accounts step up during the campaign, and churned accounts rise in the months after because the funded base is larger. Leave these seven days out of any baseline used for a trend.

## fct_savings_daily and dim_account end on the run's as-of date, 27 December 2026
**Type:** refactor. **Affects:** [dim_account](tables/dim_account.md), [fct_savings_daily](tables/fct_savings_daily.md).

`fct_savings_daily` and `dim_account` now end on the as-of date passed to the run, where they ended on yesterday by the clock. A nightly run whose as-of is yesterday gives the same numbers as before. The flow and funnel tables are not cut by the as-of: they end on the last day the loaded sources hold, and the loader loads only when that day is the as-of.

## The calendar starts on a fixed day, 28 December 2026
**Type:** refactor. **Affects:** [dim_account](tables/dim_account.md), [fct_savings_daily](tables/fct_savings_daily.md).

The calendar behind `fct_savings_daily` and `dim_account` now starts on 1 June 2026, set in the dbt project, where it started on the day of the first transaction. The first transaction is on that same day, so no number moves.

## Savings staging keeps one row per key, 28 December 2026
**Type:** refactor. **Affects:** [fct_savings_daily](tables/fct_savings_daily.md), [agg_savings_flow_daily](tables/agg_savings_flow_daily.md), [fct_deposit_funnel_daily](tables/fct_deposit_funnel_daily.md), [dim_account](tables/dim_account.md).

The four savings tables now read the raw database on Snowflake. The loader brings each file of the previous day a second time, so the raw tables hold a row more than once, and staging keeps the copy that was loaded last. No metric changes its definition, and no published number moved, because these tables have not been built on Snowflake yet.

## Savings tables are rebuilt by a window of days, and the user is hashed, 28 December 2026
**Type:** refactor. **Affects:** [fct_savings_daily](tables/fct_savings_daily.md), [agg_savings_flow_daily](tables/agg_savings_flow_daily.md), [fct_deposit_funnel_daily](tables/fct_deposit_funnel_daily.md), [dim_account](tables/dim_account.md).

The three daily tables end on the as-of date of the run, the flow and funnel tables too. Each run writes the as-of day and the three days before it again, and leaves older days as they are. In `dim_account` the column `user_id` is replaced by `user_key`, its salted hash, and an account opened after the as-of is left out. No metric changes its definition, and no published number moved, because these tables have not been built on Snowflake yet.

## Two rows of one key in one load, 29 December 2026
**Type:** refactor. **Affects:** [agg_savings_flow_daily](tables/agg_savings_flow_daily.md), [dim_account](tables/dim_account.md), [fct_deposit_funnel_daily](tables/fct_deposit_funnel_daily.md), [fct_savings_daily](tables/fct_savings_daily.md).

When one load brought the same key twice with the same load time, staging kept either row. It now keeps the row of the later file. The sample files hold no key twice in one load, so no published number moved. The descriptions of the gold tables and columns also become comments in the warehouse, which changes no value.

## Load sources on the table pages, 31 December 2026
**Type:** refactor. **Affects:** [agg_savings_flow_daily](tables/agg_savings_flow_daily.md), [dim_account](tables/dim_account.md), [fct_deposit_funnel_daily](tables/fct_deposit_funnel_daily.md), [fct_savings_daily](tables/fct_savings_daily.md).

The page of each table names the load sources behind its columns, so a reader can look up in [data health](../data_health/index.md) whether they arrived in full. In this area they are the feeds `wallet_transactions` and `app_events`. The dbt project gained the variable `short_load_share`, which no table of this area reads. No published number moved.
