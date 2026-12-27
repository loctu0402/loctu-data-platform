with latest_accounts as (
    {{ dedupe(source('wallet', 'accounts'), 'account_id') }}
)

select
    account_id,
    user_id,
    opened_at,
    {{ local_date('opened_at') }} as opened_date,
    acquisition_channel,
    segment
from latest_accounts
