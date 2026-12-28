{{ config(incremental_strategy='merge', unique_key='account_id') }}

with latest_accounts as (
    {{ dedupe(source('wallet', 'accounts'), 'account_id') }}
),

accounts as (
    select
        account_id,
        user_id,
        to_date(convert_timezone('Asia/Ho_Chi_Minh', opened_at)) as opened_date,
        acquisition_channel,
        segment
    from latest_accounts
),

latest_day as (
    select
        account_id,
        end_balance,
        lifecycle_state
    from {{ ref('one_to_one__account_day') }}
    where date_day <= {{ as_of() }}
    qualify row_number() over (partition by account_id order by date_day desc) = 1
),

first_funded as (
    select
        account_id,
        min(date_day) as first_funded_date
    from {{ ref('one_to_one__account_day') }}
    where date_day <= {{ as_of() }} and is_funded
    group by account_id
)

select
    accounts.account_id,
    accounts.user_id,
    accounts.opened_date,
    accounts.acquisition_channel,
    accounts.segment,
    first_funded.first_funded_date,
    latest_day.end_balance as current_balance,
    latest_day.lifecycle_state as current_state
from accounts
left join first_funded on accounts.account_id = first_funded.account_id
left join latest_day on accounts.account_id = latest_day.account_id
where accounts.opened_date <= {{ as_of() }}
