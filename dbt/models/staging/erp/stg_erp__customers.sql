select
    customer_id,
    customer_name,
    country as country_code,
    currency as currency_code,
    segment,
    payment_terms_days,
    credit_limit_eur,
    vat_rate
from {{ source('erp', 'erp_customers') }} as src
where {{ current_extract_filter() }}
