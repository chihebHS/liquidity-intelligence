select
    series_id,
    observation_date,
    cast(value as decimal(28, 10)) as observation_value
from {{ source('market', 'market_macro_observations') }}
