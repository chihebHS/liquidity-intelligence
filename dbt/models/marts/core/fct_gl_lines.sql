select
    g.gl_line_key,
    g.entry_id,
    g.line_no,
    g.posting_date,
    datefromparts(year(g.posting_date), month(g.posting_date), 1) as month_start,
    g.journal_code,
    g.account_number,
    a.account_name,
    a.statement,
    a.account_category,
    g.debit_eur,
    g.credit_eur,
    g.net_debit_eur,
    g.currency_code,
    g.amount_fx,
    g.fx_rate,
    g.source_type,
    g.source_id,
    g.description
from {{ ref('stg_erp__gl_entries') }} as g
inner join {{ ref('stg_erp__chart_of_accounts') }} as a on a.account_number = g.account_number
