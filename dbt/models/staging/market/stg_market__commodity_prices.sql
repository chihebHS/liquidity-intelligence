select
    commodity,
    price_date,
    cast(value as decimal(28, 6)) as price_usd,
    unit
from {{ source('market', 'market_commodity_prices') }}
