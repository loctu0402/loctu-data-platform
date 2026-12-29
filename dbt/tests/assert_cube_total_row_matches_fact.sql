with savings_flows as (
    select
        date_day,
        'cash_in' as txn_type,
        cash_in_amount as amount,
        depositing_accounts as accounts
    from {{ ref('fct_savings_daily') }}
    where date_day <= {{ as_of() }}
    union all
    select
        date_day,
        'cash_out' as txn_type,
        cash_out_amount as amount,
        withdrawing_accounts as accounts
    from {{ ref('fct_savings_daily') }}
    where date_day <= {{ as_of() }}
),

cube_total as (
    select
        date_day,
        txn_type,
        amount,
        accounts
    from {{ ref('agg_savings_flow_daily') }}
    where channel = 'all' and segment = 'all' and date_day <= {{ as_of() }}
)

select
    savings_flows.date_day,
    savings_flows.txn_type,
    savings_flows.amount as savings_amount,
    cube_total.amount as cube_amount,
    savings_flows.accounts as savings_accounts,
    cube_total.accounts as cube_accounts
from savings_flows
left join cube_total on savings_flows.date_day = cube_total.date_day and savings_flows.txn_type = cube_total.txn_type
where
    savings_flows.amount > 0
    and (
        cube_total.amount is null
        or abs(savings_flows.amount - cube_total.amount) > 1
        or savings_flows.accounts != cube_total.accounts
    )
