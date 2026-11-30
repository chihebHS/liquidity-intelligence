-- Monthly movement and closing balance (debit positive) for every account and month,
-- including months without movement.
with movements as (
    select
        account_number,
        datefromparts(year(posting_date), month(posting_date), 1) as month_start,
        sum(net_debit_eur) as movement_eur
    from {{ ref('stg_erp__gl_entries') }}
    group by account_number, datefromparts(year(posting_date), month(posting_date), 1)
),

grid as (
    select a.account_number, m.month_start, m.period_end
    from {{ ref('stg_erp__chart_of_accounts') }} as a
    cross join {{ ref('int_months') }} as m
)

select
    g.account_number,
    g.month_start,
    g.period_end,
    coalesce(mv.movement_eur, 0) as movement_eur,
    sum(coalesce(mv.movement_eur, 0)) over (
        partition by g.account_number order by g.month_start rows unbounded preceding
    ) as closing_balance_eur
from grid as g
left join movements as mv
    on mv.account_number = g.account_number and mv.month_start = g.month_start
