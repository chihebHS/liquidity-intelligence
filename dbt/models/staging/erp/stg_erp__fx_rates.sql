select
    rate_date,
    currency as currency_code,
    rate_per_eur
from {{ source('erp', 'erp_fx_rates') }} as src
where {{ current_extract_filter() }}
