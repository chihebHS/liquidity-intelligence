-- Assets equal liabilities plus equity at every month end.
select month_start, total_assets_eur, total_liabilities_and_equity_eur
from {{ ref('mart_balance_sheet_monthly') }}
where abs(total_assets_eur - total_liabilities_and_equity_eur) > 0.01
