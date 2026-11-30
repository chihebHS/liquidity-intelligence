-- Business plausibility once a full window of history exists: a B2B distributor with
-- 30-60 day terms cannot have a DSO below 20 or above 180 days, nor a negative DIO.
select month_start, dso_days, dpo_days, dio_days
from {{ ref('mart_working_capital_monthly') }}
where is_full_window = 1
  and (dso_days not between 20 and 180 or dpo_days not between 5 and 180
       or dio_days not between 0 and 365)
