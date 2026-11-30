-- Calendar from the first ledger posting to 26 weeks after the extract date (forecast
-- horizon). 1900-01-01 was a Monday, which makes the weekday arithmetic independent of
-- the server's DATEFIRST setting.
with bounds as (
    select
        (select min(posting_date) from {{ ref('stg_erp__gl_entries') }}) as first_day,
        dateadd(week, 26, (select as_of_date from {{ ref('stg_erp__current_extract') }}))
            as last_day
),

spine as (
    {{ date_spine('(select first_day from bounds)', '(select last_day from bounds)') }}
)

select
    cast(s.date_day as date) as date_day,
    datefromparts(year(s.date_day), month(s.date_day), 1) as month_start,
    eomonth(s.date_day) as month_end,
    year(s.date_day) as calendar_year,
    month(s.date_day) as calendar_month,
    datepart(quarter, s.date_day) as calendar_quarter,
    cast(dateadd(day, -(datediff(day, '19000101', s.date_day) % 7), s.date_day) as date)
        as week_start,
    datediff(day, '19000101', s.date_day) % 7 + 1 as iso_weekday,
    case when h.holiday_date is not null then 1 else 0 end as is_public_holiday,
    case
        when datediff(day, '19000101', s.date_day) % 7 < 5 and h.holiday_date is null then 1
        else 0
    end as is_business_day,
    h.holiday_name
from spine as s
left join {{ ref('french_public_holidays') }} as h
    on h.holiday_date = cast(s.date_day as date)
