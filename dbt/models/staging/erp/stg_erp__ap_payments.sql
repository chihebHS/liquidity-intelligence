select
    payment_id,
    invoice_id,
    supplier_id,
    payment_date,
    currency as currency_code,
    amount,
    fx_rate,
    amount_eur,
    cleared_amount_eur,
    cleared_amount_eur - amount_eur as fx_result_eur,
    bank_tx_id
from {{ source('erp', 'erp_ap_payments') }} as src
where {{ current_extract_filter() }}
