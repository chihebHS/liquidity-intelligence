select
    bank_tx_id,
    bank_account_id,
    value_date,
    datefromparts(year(value_date), month(value_date), 1) as month_start,
    amount_eur,
    inflow_eur,
    outflow_eur,
    counterparty,
    reference,
    description,
    cash_category,
    case
        when cash_category = 'debt_service' then 'financing'
        else 'operating'
    end as cash_flow_section
from {{ ref('stg_erp__bank_transactions') }}
