select
    facility_id,
    facility_type,
    lender,
    currency as currency_code,
    limit_eur,
    drawn_eur,
    limit_eur - drawn_eur as undrawn_eur,
    interest_rate as interest_rate_terms,
    commitment_fee_bps,
    maturity_date
from {{ source('erp', 'erp_credit_facilities') }} as src
where {{ current_extract_filter() }}
