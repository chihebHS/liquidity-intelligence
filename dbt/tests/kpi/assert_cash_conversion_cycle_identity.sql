-- CCC = DSO + DIO - DPO (guards against a formula edited in one place only).
select month_start
from {{ ref('mart_working_capital_monthly') }}
where abs(cash_conversion_cycle_days - (dso_days + dio_days - dpo_days)) > 0.0001
