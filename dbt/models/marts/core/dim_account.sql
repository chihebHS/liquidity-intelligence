select
    account_number,
    account_name,
    statement,
    account_category,
    normal_balance,
    left(account_number, 1) as pcg_class
from {{ ref('stg_erp__chart_of_accounts') }}
