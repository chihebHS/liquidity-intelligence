-- Customer credit risk as of the extract date: exposure, concentration, overdue share,
-- credit-limit use and the trend of payment delays (last 90 days vs the 90 before).
{% set overdue_threshold = var('risk_overdue_share_threshold') %}
{% set delay_increase = var('risk_delay_increase_days') %}
with as_of as (
    select as_of_date from {{ ref('stg_erp__current_extract') }}
),

payments as (
    select
        r.customer_id,
        sum(case when r.receipt_date > dateadd(day, -90, a.as_of_date)
            then r.cleared_amount_eur * datediff(day, i.due_date, r.receipt_date) end)
            / nullif(sum(case when r.receipt_date > dateadd(day, -90, a.as_of_date)
            then r.cleared_amount_eur end), 0) as avg_days_late_last_90d,
        sum(case when r.receipt_date <= dateadd(day, -90, a.as_of_date)
                  and r.receipt_date > dateadd(day, -180, a.as_of_date)
            then r.cleared_amount_eur * datediff(day, i.due_date, r.receipt_date) end)
            / nullif(sum(case when r.receipt_date <= dateadd(day, -90, a.as_of_date)
                  and r.receipt_date > dateadd(day, -180, a.as_of_date)
            then r.cleared_amount_eur end), 0) as avg_days_late_prior_90d,
        sum(case when r.receipt_date > dateadd(day, -365, a.as_of_date)
            then r.amount_eur else 0 end) as collected_12m_eur
    from {{ ref('stg_erp__ar_receipts') }} as r
    inner join {{ ref('stg_erp__ar_invoices') }} as i on i.invoice_id = r.invoice_id
    cross join as_of as a
    group by r.customer_id
),

sales as (
    select
        i.customer_id,
        sum(case when i.issue_date > dateadd(day, -365, a.as_of_date)
            then i.net_amount_eur else 0 end) as revenue_12m_eur,
        sum(case when i.written_off_date > dateadd(day, -365, a.as_of_date)
            then i.written_off_amount_eur else 0 end) as written_off_12m_eur
    from {{ ref('stg_erp__ar_invoices') }} as i
    cross join as_of as a
    group by i.customer_id
),

exposure as (
    select
        c.customer_id,
        c.customer_name,
        c.segment,
        c.country_code,
        c.currency_code,
        c.payment_terms_days,
        c.credit_limit_eur,
        coalesce(g.open_amount_eur, 0) as open_amount_eur,
        coalesce(g.overdue_eur, 0) as overdue_eur,
        coalesce(g.overdue_90_plus_eur, 0) as overdue_90_plus_eur,
        coalesce(s.revenue_12m_eur, 0) as revenue_12m_eur,
        coalesce(s.written_off_12m_eur, 0) as written_off_12m_eur,
        p.avg_days_late_last_90d,
        p.avg_days_late_prior_90d
    from {{ ref('stg_erp__customers') }} as c
    left join {{ ref('mart_ar_aging') }} as g on g.customer_id = c.customer_id
    left join sales as s on s.customer_id = c.customer_id
    left join payments as p on p.customer_id = c.customer_id
),

scored as (
    select
        *,
        {{ safe_divide('open_amount_eur', 'sum(open_amount_eur) over ()') }}
            as share_of_total_ar_pct,
        {{ safe_divide('overdue_eur', 'open_amount_eur') }} as overdue_share_pct,
        {{ safe_divide('open_amount_eur', 'credit_limit_eur') }} as credit_limit_use_pct,
        avg_days_late_last_90d - avg_days_late_prior_90d as delay_trend_days
    from exposure
)

select
    *,
    case
        when overdue_share_pct >= {{ overdue_threshold }} and share_of_total_ar_pct >= 0.05
            then 'high'
        when delay_trend_days >= {{ delay_increase }} and open_amount_eur > 0 then 'high'
        -- a few stale small items are noise: 90+ overdue matters from 10% of the exposure
        when overdue_90_plus_eur >= 0.10 * open_amount_eur and open_amount_eur > 0
            then 'medium'
        when credit_limit_use_pct > 1 then 'medium'
        when overdue_share_pct >= {{ overdue_threshold }} then 'medium'
        else 'low'
    end as risk_level,
    concat_ws('; ',
        case when overdue_share_pct >= {{ overdue_threshold }} then 'high overdue share' end,
        case when delay_trend_days >= {{ delay_increase }} then 'payment delays increasing' end,
        case when overdue_90_plus_eur > 0 then 'items overdue 90+ days' end,
        case when credit_limit_use_pct > 1 then 'credit limit exceeded' end,
        case when share_of_total_ar_pct >= 0.10 then 'concentration above 10% of AR' end
    ) as risk_reasons
from scored
