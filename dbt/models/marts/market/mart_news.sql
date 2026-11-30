select
    article_id,
    publisher,
    published_at,
    cast(published_at as date) as published_date,
    title,
    url,
    summary
from {{ ref('stg_market__news_articles') }}
