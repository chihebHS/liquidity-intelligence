-- Cash received and amounts written off per sales invoice, up to the extract date.
with receipts as (
    select
        invoice_id,
        sum(cleared_amount_eur) as cleared_eur,
        sum(amount_eur) as received_eur,
        count(*) as receipt_count,
        min(receipt_date) as first_receipt_date,
        max(receipt_date) as last_receipt_date
    from {{ ref('stg_erp__ar_receipts') }}
    group by invoice_id
)

select
    i.invoice_id,
    coalesce(r.cleared_eur, 0) as cleared_eur,
    coalesce(r.received_eur, 0) as received_eur,
    coalesce(r.receipt_count, 0) as receipt_count,
    r.first_receipt_date,
    r.last_receipt_date,
    i.written_off_amount_eur
from {{ ref('stg_erp__ar_invoices') }} as i
left join receipts as r on r.invoice_id = i.invoice_id
