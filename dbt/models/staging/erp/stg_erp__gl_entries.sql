select
    concat(cast(entry_id as varchar(20)), '-', cast(line_no as varchar(10))) as gl_line_key,
    entry_id,
    line_no,
    posting_date,
    journal_code,
    account_number,
    debit_eur,
    credit_eur,
    debit_eur - credit_eur as net_debit_eur,
    currency as currency_code,
    amount_fx,
    fx_rate,
    source_type,
    source_id,
    description
from {{ source('erp', 'erp_gl_entries') }} as src
where {{ current_extract_filter() }}
