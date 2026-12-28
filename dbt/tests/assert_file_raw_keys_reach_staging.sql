with raw_keys as (
    select
        'accounts' as table_name,
        account_id as key_value
    from {{ source('wallet', 'accounts') }}
    union all
    select
        'transactions' as table_name,
        txn_id as key_value
    from {{ source('wallet', 'transactions') }}
    union all
    select
        'daily_rates' as table_name,
        cast(rate_date as varchar) as key_value
    from {{ source('wallet', 'daily_rates') }}
    union all
    select
        'events' as table_name,
        event_id as key_value
    from {{ source('app', 'events') }}
),

staging_keys as (
    select
        'accounts' as table_name,
        account_id as key_value
    from {{ ref('stg_wallet__accounts') }}
    union all
    select
        'transactions' as table_name,
        txn_id as key_value
    from {{ ref('stg_wallet__transactions') }}
    union all
    select
        'daily_rates' as table_name,
        cast(rate_date as varchar) as key_value
    from {{ ref('stg_wallet__daily_rates') }}
    union all
    select
        'events' as table_name,
        event_id as key_value
    from {{ ref('stg_app__events') }}
)

select distinct
    raw_keys.table_name,
    raw_keys.key_value
from raw_keys
left join staging_keys on raw_keys.table_name = staging_keys.table_name and raw_keys.key_value = staging_keys.key_value
where staging_keys.key_value is null
