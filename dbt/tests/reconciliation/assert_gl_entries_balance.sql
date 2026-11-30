-- Every journal entry balances to the cent (double entry).
select entry_id, sum(net_debit_eur) as imbalance_eur
from {{ ref('stg_erp__gl_entries') }}
group by entry_id
having sum(net_debit_eur) <> 0
