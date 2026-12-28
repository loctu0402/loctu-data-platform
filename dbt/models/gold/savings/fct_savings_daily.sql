{{ config(
    materialized='incremental',
    incremental_strategy='delete+insert',
    unique_key='date_day',
    on_schema_change='append_new_columns'
) }}

with daily as (
    select
        date_day,
        sum(end_balance) as aum_end,
        sum(cash_in_amount) as cash_in_amount,
        sum(cash_out_amount) as cash_out_amount,
        sum(interest_amount) as interest_amount,
        sum(case when is_funded then 1 else 0 end) as funded_accounts,
        sum(case when lifecycle_state = 'new' then 1 else 0 end) as new_funded_accounts,
        sum(case when lifecycle_state = 'reactivated' then 1 else 0 end) as reactivated_accounts,
        sum(case when lifecycle_state = 'churned' then 1 else 0 end) as churned_accounts,
        sum(case when cash_in_amount > 0 then 1 else 0 end) as depositing_accounts,
        sum(case when cash_out_amount > 0 then 1 else 0 end) as withdrawing_accounts
    from {{ ref('int_wallet__account_day') }}
    where
        date_day <= {{ as_of() }}
        {% if is_incremental() %}
            and date_day >= {{ dbt.dateadd('day', '-' ~ var('lookback_days'), as_of()) }}
        {% endif %}
    group by date_day
)

select
    daily.date_day,
    round(daily.aum_end, 2) as aum_end,
    round(daily.cash_in_amount, 2) as cash_in_amount,
    round(daily.cash_out_amount, 2) as cash_out_amount,
    round(daily.interest_amount, 2) as interest_amount,
    round(daily.cash_in_amount - daily.cash_out_amount, 2) as net_flow_amount,
    daily.funded_accounts,
    daily.new_funded_accounts,
    daily.reactivated_accounts,
    daily.churned_accounts,
    daily.depositing_accounts,
    daily.withdrawing_accounts,
    rates.annual_rate
from daily
left join {{ ref('stg_wallet__daily_rates') }} as rates on daily.date_day = rates.rate_date
