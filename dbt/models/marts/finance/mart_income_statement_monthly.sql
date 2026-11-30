-- Monthly P&L from the ledger (EUR). Signs: revenue positive, costs positive.
with pl as (
    select
        b.month_start,
        b.period_end,
        sum(case when a.account_category = 'revenue' then -b.movement_eur else 0 end)
            as revenue_eur,
        sum(case when a.account_category = 'cogs' then b.movement_eur else 0 end) as cogs_eur,
        sum(case when a.account_category = 'payroll' then b.movement_eur else 0 end)
            as payroll_eur,
        sum(case when a.account_category = 'opex' and b.account_number <> '654000'
            then b.movement_eur else 0 end) as operating_expenses_eur,
        sum(case when b.account_number = '654000' then b.movement_eur else 0 end)
            as bad_debt_eur,
        sum(case when b.account_number = '661100' then b.movement_eur else 0 end)
            as interest_expense_eur,
        sum(case when b.account_number in ('666000', '766000') then -b.movement_eur else 0 end)
            as fx_result_eur,
        sum(case when b.account_number = '695000' then b.movement_eur else 0 end)
            as income_tax_eur
    from {{ ref('int_gl_account_monthly') }} as b
    inner join {{ ref('stg_erp__chart_of_accounts') }} as a
        on a.account_number = b.account_number
    where a.statement = 'PL'
    group by b.month_start, b.period_end
)

select
    month_start,
    period_end,
    revenue_eur,
    cogs_eur,
    revenue_eur - cogs_eur as gross_profit_eur,
    {{ safe_divide('revenue_eur - cogs_eur', 'revenue_eur') }} as gross_margin_pct,
    payroll_eur,
    operating_expenses_eur,
    bad_debt_eur,
    revenue_eur - cogs_eur - payroll_eur - operating_expenses_eur - bad_debt_eur as ebitda_eur,
    {{ safe_divide('revenue_eur - cogs_eur - payroll_eur - operating_expenses_eur - bad_debt_eur',
                   'revenue_eur') }} as ebitda_margin_pct,
    interest_expense_eur,
    fx_result_eur,
    income_tax_eur,
    revenue_eur - cogs_eur - payroll_eur - operating_expenses_eur - bad_debt_eur
        - interest_expense_eur + fx_result_eur - income_tax_eur as net_income_eur
from pl
