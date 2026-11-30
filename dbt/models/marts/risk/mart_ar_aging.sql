-- Receivables aging by customer as of the extract date (open items only, EUR).
select
    i.customer_id,
    c.customer_name,
    c.segment,
    sum(i.open_amount_eur) as open_amount_eur,
    sum(case when i.aging_bucket = 'not_due' then i.open_amount_eur else 0 end) as not_due_eur,
    sum(case when i.aging_bucket = '01-30' then i.open_amount_eur else 0 end)
        as overdue_01_30_eur,
    sum(case when i.aging_bucket = '31-60' then i.open_amount_eur else 0 end)
        as overdue_31_60_eur,
    sum(case when i.aging_bucket = '61-90' then i.open_amount_eur else 0 end)
        as overdue_61_90_eur,
    sum(case when i.aging_bucket = '90+' then i.open_amount_eur else 0 end) as overdue_90_plus_eur,
    sum(case when i.days_overdue > 0 then i.open_amount_eur else 0 end) as overdue_eur,
    count(*) as open_invoice_count
from {{ ref('fct_ar_invoices') }} as i
inner join {{ ref('stg_erp__customers') }} as c on c.customer_id = i.customer_id
where i.open_amount_eur > 0
group by i.customer_id, c.customer_name, c.segment
