with cube_total as (
    select
        date_day,
        amount,
        accounts
    from {{ ref('agg_savings_flow_daily') }}
    where txn_type = 'cash_in' and channel = 'all' and segment = 'all' and date_day <= {{ as_of() }}
)

select
    savings.date_day,
    savings.cash_in_amount,
    cube_total.amount,
    savings.depositing_accounts,
    cube_total.accounts
from {{ ref('fct_savings_daily') }} as savings
left join cube_total on savings.date_day = cube_total.date_day
where
    savings.date_day <= {{ as_of() }}
    and savings.cash_in_amount > 0
    and (
        cube_total.amount is null
        or abs(savings.cash_in_amount - cube_total.amount) > 1
        or savings.depositing_accounts != cube_total.accounts
    )
