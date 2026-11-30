select
    article_id,
    feed,
    case feed
        when 'ecb_press' then 'European Central Bank'
        when 'fed_press' then 'Federal Reserve'
    end as publisher,
    published_at,
    title,
    url,
    summary
from {{ source('market', 'market_news_articles') }}
