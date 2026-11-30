-- Sales invoices with their settlement status as of the extract date.
-- open_amount_eur is in historical EUR (the rate of the invoice), like the ledger.
with base as (
    select
        i.invoice_id,
        i.customer_id,
        i.issue_date,
        i.due_date,
        i.currency_code,
        i.gross_amount,
        i.net_amount_eur,
        i.vat_amount_eur,
        i.gross_amount_eur,
        s.cleared_eur,
        s.received_eur,
        s.receipt_count,
        s.first_receipt_date,
        s.last_receipt_date,
        i.written_off_date,
        s.written_off_amount_eur,
        i.gross_amount_eur - s.cleared_eur - s.written_off_amount_eur as open_amount_eur,
        e.as_of_date
    from {{ ref('stg_erp__ar_invoices') }} as i
    inner join {{ ref('int_ar_settlements') }} as s on s.invoice_id = i.invoice_id
    cross join {{ ref('stg_erp__current_extract') }} as e
)

select
    invoice_id,
    customer_id,
    issue_date,
    due_date,
    currency_code,
    gross_amount,
    net_amount_eur,
    vat_amount_eur,
    gross_amount_eur,
    cleared_eur,
    received_eur,
    receipt_count,
    first_receipt_date,
    last_receipt_date,
    written_off_date,
    written_off_amount_eur,
    open_amount_eur,
    case
        when written_off_amount_eur > 0 then 'written_off'
        when open_amount_eur = 0 then 'paid'
        when cleared_eur > 0 then 'partially_paid'
        else 'open'
    end as settlement_status,
    case when open_amount_eur > 0 and due_date < as_of_date
        then datediff(day, due_date, as_of_date) else 0 end as days_overdue,
    case
        when open_amount_eur = 0 then 'settled'
        when due_date >= as_of_date then 'not_due'
        when datediff(day, due_date, as_of_date) <= 30 then '01-30'
        when datediff(day, due_date, as_of_date) <= 60 then '31-60'
        when datediff(day, due_date, as_of_date) <= 90 then '61-90'
        else '90+'
    end as aging_bucket,
    case when open_amount_eur = 0 and written_off_amount_eur = 0
        then datediff(day, issue_date, last_receipt_date) end as days_to_collect,
    case when open_amount_eur = 0 and written_off_amount_eur = 0
        then datediff(day, due_date, last_receipt_date) end as days_paid_after_due
from base
