-- Daily ledger flows used by the trailing-window ratios, excluding the opening entry.
select
    posting_date,
    sum(case when journal_code = 'VE' and account_number = '411000' then debit_eur else 0 end)
        as gross_sales_eur,
    sum(case when journal_code = 'VE' and account_number = '707000' then credit_eur else 0 end)
        as net_sales_eur,
    sum(case when journal_code = 'AC' and account_number = '401000' then credit_eur else 0 end)
        as gross_purchases_eur,
    sum(case when account_number in ('607000', '603700') then net_debit_eur else 0 end)
        as cogs_eur
from {{ ref('stg_erp__gl_entries') }}
where journal_code <> 'AN'
group by posting_date
