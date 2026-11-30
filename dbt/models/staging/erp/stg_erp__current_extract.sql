-- The extract in force: the most recent as-of date, then the most recent load.
-- One row. Every other ERP staging model filters on it.
select top 1
    _extract_id as extract_id,
    cast(as_of as date) as as_of_date,
    _ingested_at as ingested_at
from {{ source('erp', 'erp_credit_facilities') }}
order by as_of desc, _ingested_at desc
