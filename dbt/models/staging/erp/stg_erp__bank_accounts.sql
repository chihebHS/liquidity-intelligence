select
    bank_account_id,
    bank_name,
    currency as currency_code,
    opening_date,
    opening_balance_eur
from {{ source('erp', 'erp_bank_accounts') }} as src
where {{ current_extract_filter() }}
