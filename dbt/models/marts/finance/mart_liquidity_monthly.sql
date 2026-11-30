-- Liquidity headroom at each month end: cash plus the undrawn revolving facility,
-- net debt, and how many months of average operating outflows the headroom covers.
with facilities as (
    select
        sum(case when facility_type = 'revolving_credit_facility' then undrawn_eur else 0 end)
            as rcf_undrawn_eur,
        sum(case when facility_type = 'revolving_credit_facility' then limit_eur else 0 end)
            as rcf_limit_eur
    from {{ ref('stg_erp__credit_facilities') }}
),

outflows as (
    select
        month_start,
        sum(case when cash_flow_section = 'operating' then outflow_eur else 0 end)
            as operating_outflows_eur
    from {{ ref('fct_bank_transactions') }}
    group by month_start
)

select
    b.month_start,
    b.period_end,
    b.cash_eur,
    f.rcf_limit_eur,
    f.rcf_undrawn_eur,
    b.cash_eur + f.rcf_undrawn_eur as total_liquidity_eur,
    b.financial_debt_eur,
    b.financial_debt_eur - b.cash_eur as net_debt_eur,
    avg(coalesce(o.operating_outflows_eur, 0)) over (
        order by b.month_start rows between 2 preceding and current row
    ) as avg_monthly_operating_outflows_3m_eur,
    {{ safe_divide('b.cash_eur + f.rcf_undrawn_eur',
                   'avg(coalesce(o.operating_outflows_eur, 0)) over (order by b.month_start '
                   'rows between 2 preceding and current row)') }} as liquidity_cover_months
from {{ ref('mart_balance_sheet_monthly') }} as b
cross join facilities as f
left join outflows as o on o.month_start = b.month_start
