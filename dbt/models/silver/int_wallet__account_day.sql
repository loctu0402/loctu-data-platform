{{ config(
    materialized='incremental',
    incremental_strategy='delete+insert',
    unique_key='date_day',
    on_schema_change='append_new_columns'
) }}

with flows as (
    select
        account_id,
        txn_date as date_day,
        sum(case when txn_type = 'cash_in' then amount else 0 end) as cash_in_amount,
        sum(case when txn_type = 'cash_out' then amount else 0 end) as cash_out_amount,
        sum(case when txn_type = 'interest' then amount else 0 end) as interest_amount
    from {{ ref('stg_wallet__transactions') }}
    where is_success
    group by account_id, txn_date
),

account_days as (
    select
        accounts.account_id,
        calendar.date_day
    from {{ ref('stg_wallet__accounts') }} as accounts
    inner join {{ ref('util_calendar') }} as calendar on accounts.opened_date <= calendar.date_day
),

daily_flows as (
    select
        account_days.account_id,
        account_days.date_day,
        coalesce(flows.cash_in_amount, 0) as cash_in_amount,
        coalesce(flows.cash_out_amount, 0) as cash_out_amount,
        coalesce(flows.interest_amount, 0) as interest_amount
    from account_days
    left join flows on account_days.account_id = flows.account_id and account_days.date_day = flows.date_day
),

balances as (
    select
        account_id,
        date_day,
        cash_in_amount,
        cash_out_amount,
        interest_amount,
        sum(cash_in_amount - cash_out_amount + interest_amount)
            over (partition by account_id order by date_day rows between unbounded preceding and current row) as end_balance
    from daily_flows
),

funding as (
    select
        account_id,
        date_day,
        cash_in_amount,
        cash_out_amount,
        interest_amount,
        end_balance,
        end_balance >= 1 as is_funded,
        coalesce(lag(end_balance >= 1) over (partition by account_id order by date_day), false) as was_funded_yesterday,
        coalesce(max(case when end_balance >= 1 then 1 else 0 end)
            over (partition by account_id order by date_day rows between unbounded preceding and 1 preceding), 0) = 1 as was_ever_funded
    from balances
)

select
    account_id,
    date_day,
    cash_in_amount,
    cash_out_amount,
    interest_amount,
    round(end_balance, 2) as end_balance,
    is_funded,
    case
        when is_funded and not was_funded_yesterday and not was_ever_funded then 'new'
        when is_funded and not was_funded_yesterday then 'reactivated'
        when not is_funded and was_funded_yesterday then 'churned'
        when is_funded then 'retained'
        else 'inactive'
    end as lifecycle_state
from funding
where
    date_day <= {{ as_of() }}
    {% if is_incremental() %}
        and date_day >= {{ dbt.dateadd('day', '-' ~ var('lookback_days'), as_of()) }}
    {% endif %}
