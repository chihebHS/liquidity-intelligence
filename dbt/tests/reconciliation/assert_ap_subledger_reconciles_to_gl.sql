-- Unpaid supplier invoices equal the suppliers control account (401000, credit balance).
with subledger as (
    select sum(open_amount_eur) as amount_eur from {{ ref('fct_ap_invoices') }}
),
ledger as (
    select -closing_balance_eur as amount_eur
    from {{ ref('int_gl_account_monthly') }}
    where account_number = '401000'
      and month_start = (select max(month_start) from {{ ref('int_months') }})
)
select s.amount_eur as subledger_eur, l.amount_eur as ledger_eur
from subledger as s cross join ledger as l
where abs(s.amount_eur - l.amount_eur) > 0.01
