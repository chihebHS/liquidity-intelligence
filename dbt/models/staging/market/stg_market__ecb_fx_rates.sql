select
    rate_date,
    currency as currency_code,
    rate_per_eur
from {{ source('market', 'market_ecb_fx_rates') }}
