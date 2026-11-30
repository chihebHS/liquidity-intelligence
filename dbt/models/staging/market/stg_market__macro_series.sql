select
    series_id,
    title as series_title,
    units,
    frequency,
    last_updated
from {{ source('market', 'market_macro_series') }}
