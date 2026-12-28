{{ config(incremental_strategy='delete+insert', unique_key='date_day') }}

with latest_transactions as (
    {{ dedupe(source('wallet', 'transactions'), 'txn_id') }}
),

transactions as (
    select
        account_id,
        txn_type,
        channel,
        cast(amount as number(38, 9)) as amount,
        status = 'success' as is_success,
        to_date(convert_timezone('Asia/Ho_Chi_Minh', created_at)) as date_day
    from latest_transactions
),

accounts as (
    {{ dedupe(source('wallet', 'accounts'), 'account_id') }}
),

movements as (
    select
        transactions.date_day,
        transactions.txn_type,
        transactions.channel,
        accounts.segment,
        transactions.amount,
        transactions.account_id
    from transactions
    inner join accounts on transactions.account_id = accounts.account_id
    where transactions.is_success and transactions.txn_type in ('cash_in', 'cash_out')
)

select
    movements.date_day,
    movements.txn_type,
    iff(grouping(movements.channel) = 1, 'all', movements.channel) as channel,
    iff(grouping(movements.segment) = 1, 'all', movements.segment) as segment,
    round(sum(movements.amount), 2) as amount,
    count(*) as txn_count,
    count(distinct movements.account_id) as accounts
from movements
where
    movements.date_day <= {{ as_of() }}
    {% if is_incremental() %}
        and movements.date_day >= {{ as_of() }}
    {% endif %}
group by cube (movements.date_day, movements.txn_type, movements.channel, movements.segment)
having grouping(movements.date_day) = 0 and grouping(movements.txn_type) = 0
