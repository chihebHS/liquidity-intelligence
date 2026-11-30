-- Open sales invoices (sub-ledger) equal the customers control account (411000) at the
-- extract date. A gap means invoices or receipts were quarantined at ingestion, or a
-- posting without a document: both need an accountant's attention.
with subledger as (
    select sum(open_amount_eur) as amount_eur from {{ ref('fct_ar_invoices') }}
),
ledger as (
    select closing_balance_eur as amount_eur
    from {{ ref('int_gl_account_monthly') }}
    where account_number = '411000'
      and month_start = (select max(month_start) from {{ ref('int_months') }})
)
select s.amount_eur as subledger_eur, l.amount_eur as ledger_eur
from subledger as s cross join ledger as l
where abs(s.amount_eur - l.amount_eur) > 0.01
