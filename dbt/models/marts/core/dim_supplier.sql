select
    supplier_id,
    supplier_name,
    country_code,
    currency_code,
    supplier_category,
    payment_terms_days
from {{ ref('stg_erp__suppliers') }}
