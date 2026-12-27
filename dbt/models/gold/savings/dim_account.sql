with accounts as (
    select
        account_id,
        {{ hash_key('user_id') }} as user_key,
        opened_date,
        acquisition_channel,
        segment
    from {{ ref('stg_wallet__accounts') }}
    where opened_date <= {{ as_of() }}
),

account_days as (
    select
        account_id,
        date_day,
        end_balance,
        is_funded,
        lifecycle_state
    from {{ ref('int_wallet__account_day') }}
    where date_day <= {{ as_of() }}
),

latest_days as (
    {{ dedupe('account_days', 'account_id', order_by='date_day desc') }}
),

first_funded as (
    select
        account_id,
        min(date_day) as first_funded_date
    from account_days
    where is_funded
    group by account_id
)

select
    accounts.account_id,
    accounts.user_key,
    accounts.opened_date,
    accounts.acquisition_channel,
    accounts.segment,
    first_funded.first_funded_date,
    latest_days.end_balance as current_balance,
    latest_days.lifecycle_state as current_state
from accounts
left join first_funded on accounts.account_id = first_funded.account_id
left join latest_days on accounts.account_id = latest_days.account_id
