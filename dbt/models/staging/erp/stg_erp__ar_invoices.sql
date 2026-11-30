select
    invoice_id,
    customer_id,
    issue_date,
    due_date,
    currency as currency_code,
    net_amount,
    vat_amount,
    gross_amount,
    fx_rate,
    net_amount_eur,
    vat_amount_eur,
    gross_amount_eur,
    status as erp_status,
    written_off_date,
    coalesce(written_off_amount_eur, 0) as written_off_amount_eur
from {{ source('erp', 'erp_ar_invoices') }} as src
where {{ current_extract_filter() }}
