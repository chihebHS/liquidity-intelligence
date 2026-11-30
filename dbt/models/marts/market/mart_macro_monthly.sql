-- Monthly average of every macro series, long format (one row per series and month).
select
    o.series_id,
    s.series_title,
    s.units,
    datefromparts(year(o.observation_date), month(o.observation_date), 1) as month_start,
    avg(o.observation_value) as avg_value,
    count(*) as observation_count
from {{ ref('stg_market__macro_observations') }} as o
inner join {{ ref('stg_market__macro_series') }} as s on s.series_id = o.series_id
group by o.series_id, s.series_title, s.units,
    datefromparts(year(o.observation_date), month(o.observation_date), 1)
