select
    i.invoice_id,
    i.supplier_id,
    i.supplier_invoice_ref,
    i.invoice_date,
    i.due_date,
    i.currency_code,
    i.expense_account_number,
    i.net_amount_eur,
    i.vat_amount_eur,
    i.gross_amount_eur,
    p.payment_date,
    p.amount_eur as paid_amount_eur,
    case when p.payment_id is null then i.gross_amount_eur else 0 end as open_amount_eur,
    case when p.payment_id is null then 'open' else 'paid' end as settlement_status,
    datediff(day, i.due_date, p.payment_date) as days_paid_after_due,
    case when p.payment_id is null and i.due_date < e.as_of_date
        then datediff(day, i.due_date, e.as_of_date) else 0 end as days_overdue
from {{ ref('stg_erp__ap_invoices') }} as i
left join {{ ref('stg_erp__ap_payments') }} as p on p.invoice_id = i.invoice_id
cross join {{ ref('stg_erp__current_extract') }} as e
