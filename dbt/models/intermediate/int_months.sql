-- One row per month of history, up to the extract date.
select distinct
    d.month_start,
    case when d.month_end > e.as_of_date then e.as_of_date else d.month_end end as period_end,
    d.month_end
from {{ ref('int_dates') }} as d
cross join {{ ref('stg_erp__current_extract') }} as e
where d.date_day <= e.as_of_date
