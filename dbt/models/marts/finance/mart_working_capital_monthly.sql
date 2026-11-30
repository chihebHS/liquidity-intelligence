-- Working-capital KPIs at each month end, on a trailing window of `kpi_window_days`.
--   DSO = trade receivables / gross sales of the window x window days
--   DPO = trade payables / gross purchases of the window x window days
--   DIO = inventory / cost of goods sold of the window x window days
--   CCC = DSO + DIO - DPO ; trade working capital (BFR) = receivables + inventory - payables
-- Receivables and payables include VAT, so they are compared with gross (VAT-inclusive)
-- flows; inventory is net, so it is compared with COGS.
{% set window = var('kpi_window_days') %}
with windows as (
    select
        m.month_start,
        m.period_end,
        sum(f.gross_sales_eur) as gross_sales_window_eur,
        sum(f.net_sales_eur) as net_sales_window_eur,
        sum(f.gross_purchases_eur) as gross_purchases_window_eur,
        sum(f.cogs_eur) as cogs_window_eur,
        min(f.posting_date) as first_flow_date
    from {{ ref('int_months') }} as m
    left join {{ ref('int_gl_daily_flows') }} as f
        on f.posting_date between dateadd(day, -{{ window - 1 }}, m.period_end) and m.period_end
    group by m.month_start, m.period_end
),

balances as (
    select month_start, trade_receivables_eur, inventory_eur, trade_payables_eur
    from {{ ref('mart_balance_sheet_monthly') }}
)

select
    w.month_start,
    w.period_end,
    {{ window }} as window_days,
    -- the first months do not have a full window of history behind them
    case when datediff(day, (select min(posting_date) from {{ ref('int_gl_daily_flows') }}),
                       w.period_end) >= {{ window - 1 }} then 1 else 0 end as is_full_window,
    b.trade_receivables_eur,
    b.inventory_eur,
    b.trade_payables_eur,
    b.trade_receivables_eur + b.inventory_eur - b.trade_payables_eur
        as trade_working_capital_eur,
    w.gross_sales_window_eur,
    w.net_sales_window_eur,
    w.gross_purchases_window_eur,
    w.cogs_window_eur,
    {{ safe_divide('b.trade_receivables_eur * ' ~ window, 'w.gross_sales_window_eur') }}
        as dso_days,
    {{ safe_divide('b.trade_payables_eur * ' ~ window, 'w.gross_purchases_window_eur') }}
        as dpo_days,
    {{ safe_divide('b.inventory_eur * ' ~ window, 'w.cogs_window_eur') }} as dio_days,
    {{ safe_divide('b.trade_receivables_eur * ' ~ window, 'w.gross_sales_window_eur') }}
        + {{ safe_divide('b.inventory_eur * ' ~ window, 'w.cogs_window_eur') }}
        - {{ safe_divide('b.trade_payables_eur * ' ~ window, 'w.gross_purchases_window_eur') }}
        as cash_conversion_cycle_days,
    {{ safe_divide('b.trade_receivables_eur + b.inventory_eur - b.trade_payables_eur',
                   'w.net_sales_window_eur * 365.0 / ' ~ window) }}
        as working_capital_to_sales_pct
from windows as w
inner join balances as b on b.month_start = w.month_start
