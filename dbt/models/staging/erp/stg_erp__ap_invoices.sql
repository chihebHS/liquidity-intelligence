select
    invoice_id,
    supplier_id,
    supplier_invoice_ref,
    invoice_date,
    due_date,
    currency as currency_code,
    net_amount,
    vat_amount,
    gross_amount,
    fx_rate,
    net_amount_eur,
    vat_amount_eur,
    gross_amount_eur,
    expense_account as expense_account_number,
    status as erp_status
from {{ source('erp', 'erp_ap_invoices') }} as src
where {{ current_extract_filter() }}
