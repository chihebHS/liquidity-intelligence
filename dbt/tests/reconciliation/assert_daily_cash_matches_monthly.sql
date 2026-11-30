-- The daily cash position and the monthly cash flow statement agree at month end.
select c.month_start, c.closing_cash_eur, d.closing_balance_eur
from {{ ref('mart_cash_flow_monthly') }} as c
inner join {{ ref('fct_cash_position_daily') }} as d on d.date_day = c.period_end
where abs(c.closing_cash_eur - d.closing_balance_eur) > 0.01
