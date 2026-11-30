-- Monthly net income equals the change in retained earnings on the balance sheet.
with be as (
    select month_start, retained_earnings_period_eur,
        retained_earnings_period_eur - coalesce(lag(retained_earnings_period_eur)
            over (order by month_start), 0) as change_eur
    from {{ ref('mart_balance_sheet_monthly') }}
)
select i.month_start, i.net_income_eur, be.change_eur
from {{ ref('mart_income_statement_monthly') }} as i
inner join be on be.month_start = i.month_start
where abs(i.net_income_eur - be.change_eur) > 0.01
