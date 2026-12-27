{{ config(
    materialized='incremental',
    incremental_strategy='delete+insert',
    unique_key='date_day',
    on_schema_change='append_new_columns'
) }}

with movements as (
    select
        wallet_transactions.txn_date as date_day,
        wallet_transactions.txn_type,
        wallet_transactions.channel,
        accounts.segment,
        wallet_transactions.amount,
        wallet_transactions.account_id
    from {{ ref('stg_wallet__transactions') }} as wallet_transactions
    inner join {{ ref('stg_wallet__accounts') }} as accounts on wallet_transactions.account_id = accounts.account_id
    where
        wallet_transactions.is_success
        and wallet_transactions.txn_type in ('cash_in', 'cash_out')
        and wallet_transactions.txn_date <= {{ as_of() }}
        {% if is_incremental() %}
            and wallet_transactions.txn_date >= {{ dbt.dateadd('day', '-' ~ var('lookback_days'), as_of()) }}
        {% endif %}
)

select
    movements.date_day,
    movements.txn_type,
    case when grouping(movements.channel) = 1 then 'all' else movements.channel end as channel,
    case when grouping(movements.segment) = 1 then 'all' else movements.segment end as segment,
    round(sum(movements.amount), 2) as amount,
    count(*) as txn_count,
    count(distinct movements.account_id) as accounts
from movements
group by cube (movements.date_day, movements.txn_type, movements.channel, movements.segment)
having grouping(movements.date_day) = 0 and grouping(movements.txn_type) = 0
