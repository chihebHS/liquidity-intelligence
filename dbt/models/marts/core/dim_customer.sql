select
    customer_id,
    customer_name,
    country_code,
    currency_code,
    segment,
    payment_terms_days,
    credit_limit_eur,
    vat_rate
from {{ ref('stg_erp__customers') }}
