select
    supplier_id,
    supplier_name,
    country as country_code,
    currency as currency_code,
    category as supplier_category,
    payment_terms_days,
    vat_rate
from {{ source('erp', 'erp_suppliers') }} as src
where {{ current_extract_filter() }}
