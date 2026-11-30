-- Sum of all closing balances is zero at every month end.
select month_start, sum(closing_balance_eur) as trial_balance_eur
from {{ ref('int_gl_account_monthly') }}
group by month_start
having sum(closing_balance_eur) <> 0
