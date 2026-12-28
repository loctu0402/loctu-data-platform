{{ config(incremental_strategy='delete+insert', unique_key='date_day') }}

with daily as (
    select
        account_day.date_day,
        sum(account_day.end_balance) as aum_end,
        sum(account_day.cash_in_amount) as cash_in_amount,
        sum(account_day.cash_out_amount) as cash_out_amount,
        sum(account_day.interest_amount) as interest_amount,
        sum(iff(account_day.is_funded, 1, 0)) as funded_accounts,
        sum(iff(account_day.lifecycle_state = 'new', 1, 0)) as new_funded_accounts,
        sum(iff(account_day.lifecycle_state = 'reactivated', 1, 0)) as reactivated_accounts,
        sum(iff(account_day.lifecycle_state = 'churned', 1, 0)) as churned_accounts,
        sum(iff(account_day.cash_in_amount > 0, 1, 0)) as depositing_accounts,
        sum(iff(account_day.cash_out_amount > 0, 1, 0)) as withdrawing_accounts
    from {{ ref('one_to_one__account_day') }} as account_day
    where
        account_day.date_day <= {{ as_of() }}
        {% if is_incremental() %}
            and account_day.date_day >= {{ as_of() }}
        {% endif %}
    group by account_day.date_day
),

latest_rates as (
    {{ dedupe(source('wallet', 'daily_rates'), 'rate_date') }}
),

rates as (
    select
        rate_date,
        cast(annual_rate as float) as annual_rate
    from latest_rates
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
left join rates on daily.date_day = rates.rate_date
