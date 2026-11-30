select
    account_number,
    account_name,
    statement,
    category as account_category,
    normal_balance
from {{ source('erp', 'erp_chart_of_accounts') }} as src
where {{ current_extract_filter() }}
