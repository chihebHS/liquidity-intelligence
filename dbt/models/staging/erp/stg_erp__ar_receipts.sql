select
    receipt_id,
    invoice_id,
    customer_id,
    receipt_date,
    currency as currency_code,
    amount,
    fx_rate,
    amount_eur,
    cleared_amount_eur,
    amount_eur - cleared_amount_eur as fx_result_eur,
    bank_tx_id
from {{ source('erp', 'erp_ar_receipts') }} as src
where {{ current_extract_filter() }}
