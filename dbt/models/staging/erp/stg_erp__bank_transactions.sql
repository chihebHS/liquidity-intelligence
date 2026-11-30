select
    bank_tx_id,
    bank_account_id,
    value_date,
    amount_eur,
    case when amount_eur > 0 then amount_eur else 0 end as inflow_eur,
    case when amount_eur < 0 then -amount_eur else 0 end as outflow_eur,
    counterparty,
    reference,
    description,
    category as cash_category
from {{ source('erp', 'erp_bank_transactions') }} as src
where {{ current_extract_filter() }}
