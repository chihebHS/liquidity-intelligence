-- Bank statement balance equals the bank account in the ledger (512000) at every month end.
select b.month_start, b.cash_eur as ledger_cash_eur, c.closing_cash_eur as statement_cash_eur
from {{ ref('mart_balance_sheet_monthly') }} as b
inner join {{ ref('mart_cash_flow_monthly') }} as c on c.month_start = b.month_start
where abs(b.cash_eur - c.closing_cash_eur) > 0.01
