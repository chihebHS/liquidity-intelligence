select
    commodity,
    price_date as month_start,
    unit,
    price_usd,
    {{ safe_divide('price_usd - lag(price_usd, 1) over (partition by commodity order by price_date)',
                   'lag(price_usd, 1) over (partition by commodity order by price_date)') }}
        as change_mom_pct,
    {{ safe_divide('price_usd - lag(price_usd, 12) over (partition by commodity order by price_date)',
                   'lag(price_usd, 12) over (partition by commodity order by price_date)') }}
        as change_yoy_pct
from {{ ref('stg_market__commodity_prices') }}
