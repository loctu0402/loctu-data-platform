{{ config(incremental_strategy='delete+insert', unique_key='date_day') }}

with latest_accounts as (
    {{ dedupe(source('wallet', 'accounts'), 'account_id') }}
),

accounts as (
    select
        account_id,
        to_date(convert_timezone('Asia/Ho_Chi_Minh', opened_at)) as opened_date
    from latest_accounts
),

latest_transactions as (
    {{ dedupe(source('wallet', 'transactions'), 'txn_id') }}
),

transactions as (
    select
        account_id,
        txn_type,
        cast(amount as number(38, 9)) as amount,
        status = 'success' as is_success,
        to_date(convert_timezone('Asia/Ho_Chi_Minh', created_at)) as date_day
    from latest_transactions
),

first_transaction as (
    select min(date_day) as first_transaction_date
    from transactions
),

calendar as (
    select dateadd(day, cast(day_offsets.value as integer), first_transaction.first_transaction_date) as date_day
    from first_transaction
    inner join lateral flatten(
        input => array_generate_range(0, datediff(day, first_transaction.first_transaction_date, {{ as_of() }}) + 1)
    ) as day_offsets
),

flows as (
    select
        account_id,
        date_day,
        sum(iff(txn_type = 'cash_in', amount, 0)) as cash_in_amount,
        sum(iff(txn_type = 'cash_out', amount, 0)) as cash_out_amount,
        sum(iff(txn_type = 'interest', amount, 0)) as interest_amount
    from transactions
    where is_success
    group by account_id, date_day
),

account_days as (
    select
        accounts.account_id,
        calendar.date_day
    from accounts
    inner join calendar on accounts.opened_date <= calendar.date_day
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
        coalesce(max(iff(end_balance >= 1, 1, 0))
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
        and date_day >= {{ as_of() }}
    {% endif %}
