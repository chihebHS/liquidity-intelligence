-- Month-end balance sheet from ledger closing balances (EUR, positive amounts).
-- Retained earnings for the period are the cumulative P&L since the opening.
with balances as (
    select
        b.month_start,
        b.period_end,
        sum(case when a.account_category = 'cash' then b.closing_balance_eur else 0 end)
            as cash_eur,
        sum(case when a.account_category = 'trade_receivables' then b.closing_balance_eur
            else 0 end) as trade_receivables_eur,
        sum(case when a.account_category = 'inventory' then b.closing_balance_eur else 0 end)
            as inventory_eur,
        sum(case when a.account_category = 'tax' and a.statement = 'BS'
            then b.closing_balance_eur else 0 end) as vat_position_eur,
        sum(case when a.account_category = 'trade_payables' then -b.closing_balance_eur
            else 0 end) as trade_payables_eur,
        sum(case when a.account_category = 'debt' then -b.closing_balance_eur else 0 end)
            as financial_debt_eur,
        sum(case when a.account_category = 'equity' then -b.closing_balance_eur else 0 end)
            as share_capital_and_reserves_eur,
        sum(case when a.statement = 'PL' then -b.closing_balance_eur else 0 end)
            as retained_earnings_period_eur
    from {{ ref('int_gl_account_monthly') }} as b
    inner join {{ ref('stg_erp__chart_of_accounts') }} as a
        on a.account_number = b.account_number
    group by b.month_start, b.period_end
)

select
    month_start,
    period_end,
    cash_eur,
    trade_receivables_eur,
    inventory_eur,
    case when vat_position_eur > 0 then vat_position_eur else 0 end as vat_receivable_eur,
    cash_eur + trade_receivables_eur + inventory_eur
        + case when vat_position_eur > 0 then vat_position_eur else 0 end as total_assets_eur,
    trade_payables_eur,
    case when vat_position_eur < 0 then -vat_position_eur else 0 end as vat_payable_eur,
    financial_debt_eur,
    share_capital_and_reserves_eur,
    retained_earnings_period_eur,
    share_capital_and_reserves_eur + retained_earnings_period_eur as total_equity_eur,
    trade_payables_eur + case when vat_position_eur < 0 then -vat_position_eur else 0 end
        + financial_debt_eur + share_capital_and_reserves_eur + retained_earnings_period_eur
        as total_liabilities_and_equity_eur
from balances
