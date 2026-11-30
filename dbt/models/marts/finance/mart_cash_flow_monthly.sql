-- Monthly cash flow statement (direct method) from the bank statement.
with flows as (
    select
        month_start,
        sum(case when cash_category = 'customer_receipt' then amount_eur else 0 end)
            as customer_receipts_eur,
        sum(case when cash_category = 'supplier_payment' then amount_eur else 0 end)
            as supplier_payments_eur,
        sum(case when cash_category = 'payroll' then amount_eur else 0 end) as payroll_eur,
        sum(case when cash_category = 'rent' then amount_eur else 0 end) as rent_eur,
        sum(case when cash_category = 'tax' then amount_eur else 0 end) as taxes_eur,
        sum(case when cash_category = 'bank_fees' then amount_eur else 0 end) as bank_fees_eur,
        sum(case when cash_flow_section = 'operating' then amount_eur else 0 end)
            as operating_cash_flow_eur,
        sum(case when cash_flow_section = 'financing' then amount_eur else 0 end)
            as debt_service_eur,
        sum(amount_eur) as net_cash_flow_eur
    from {{ ref('fct_bank_transactions') }}
    group by month_start
),

opening as (
    select sum(opening_balance_eur) as opening_balance_eur
    from {{ ref('stg_erp__bank_accounts') }}
)

select
    m.month_start,
    m.period_end,
    coalesce(f.customer_receipts_eur, 0) as customer_receipts_eur,
    coalesce(f.supplier_payments_eur, 0) as supplier_payments_eur,
    coalesce(f.payroll_eur, 0) as payroll_eur,
    coalesce(f.rent_eur, 0) as rent_eur,
    coalesce(f.taxes_eur, 0) as taxes_eur,
    coalesce(f.bank_fees_eur, 0) as bank_fees_eur,
    coalesce(f.operating_cash_flow_eur, 0) as operating_cash_flow_eur,
    coalesce(f.debt_service_eur, 0) as debt_service_eur,
    -- no capital expenditure in this business: free cash flow = operating cash flow
    coalesce(f.operating_cash_flow_eur, 0) as free_cash_flow_eur,
    coalesce(f.net_cash_flow_eur, 0) as net_cash_flow_eur,
    o.opening_balance_eur + sum(coalesce(f.net_cash_flow_eur, 0)) over (
        order by m.month_start rows unbounded preceding
    ) - coalesce(f.net_cash_flow_eur, 0) as opening_cash_eur,
    o.opening_balance_eur + sum(coalesce(f.net_cash_flow_eur, 0)) over (
        order by m.month_start rows unbounded preceding
    ) as closing_cash_eur
from {{ ref('int_months') }} as m
cross join opening as o
left join flows as f on f.month_start = m.month_start
