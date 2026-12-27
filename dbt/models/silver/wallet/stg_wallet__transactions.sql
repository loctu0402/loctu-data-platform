with latest_transactions as (
    {{ dedupe(source('wallet', 'transactions'), 'txn_id') }}
)

select
    txn_id,
    account_id,
    txn_type,
    channel,
    cast(amount as numeric(38, 9)) as amount,
    cast(case when txn_type = 'cash_out' then -amount else amount end as numeric(38, 9)) as signed_amount,
    status = 'success' as is_success,
    created_at,
    {{ local_date('created_at') }} as txn_date
from latest_transactions
