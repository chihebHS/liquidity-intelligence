-- Daily bank position: opening balance plus every statement line, one row per day.
with flows as (
    select
        value_date,
        sum(inflow_eur) as inflow_eur,
        sum(outflow_eur) as outflow_eur,
        sum(amount_eur) as net_flow_eur
    from {{ ref('stg_erp__bank_transactions') }}
    group by value_date
),

accounts as (
    select min(opening_date) as opening_date, sum(opening_balance_eur) as opening_balance_eur
    from {{ ref('stg_erp__bank_accounts') }}
)

select
    d.date_day,
    d.is_business_day,
    coalesce(f.inflow_eur, 0) as inflow_eur,
    coalesce(f.outflow_eur, 0) as outflow_eur,
    coalesce(f.net_flow_eur, 0) as net_flow_eur,
    a.opening_balance_eur + sum(coalesce(f.net_flow_eur, 0)) over (
        order by d.date_day rows unbounded preceding
    ) as closing_balance_eur
from {{ ref('int_dates') }} as d
cross join accounts as a
cross join {{ ref('stg_erp__current_extract') }} as e
left join flows as f on f.value_date = d.date_day
where d.date_day between a.opening_date and e.as_of_date
