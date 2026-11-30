-- ECB reference rates next to the rates booked by the ERP. The simulated ERP uses its
-- own synthetic rate table, so the gap here is a reconciliation indicator, not an error.
select
    e.rate_date,
    e.currency_code,
    e.rate_per_eur as ecb_rate_per_eur,
    r.rate_per_eur as erp_rate_per_eur,
    case when r.rate_per_eur is not null
        then (r.rate_per_eur - e.rate_per_eur) / e.rate_per_eur * 10000 end as erp_gap_bps
from {{ ref('stg_market__ecb_fx_rates') }} as e
left join {{ ref('stg_erp__fx_rates') }} as r
    on r.rate_date = e.rate_date and r.currency_code = e.currency_code
