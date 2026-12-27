select date_day
from unnest(generate_date_array(
    (select min(txn_date) from {{ ref('stg_wallet__transactions') }}),
    {{ as_of() }}
)) as date_day
