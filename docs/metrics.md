# Financial metrics

Every KPI is defined once, in dbt (`dbt/models/marts`), and recomputed independently in
Python by `tests/integration/test_kpi_end_to_end.py`; both must agree to the cent.
Amounts are in EUR. Percentages are stored as fractions (0.27 = 27 %).

## Working capital (`marts.mart_working_capital_monthly`)

Measured at each month end on a trailing 90-day window (`kpi_window_days`).

| KPI | Definition | Why this way |
|---|---|---|
| Trade receivables | Closing balance of account 411000 (VAT included) | What customers owe |
| Trade payables | Closing balance of account 401000 (VAT included) | What Arvel owes suppliers |
| Inventory | Closing balance of account 370000 | Stock at cost |
| **BFR** (trade working capital) | receivables + inventory − payables | Cash tied up in operations |
| **DSO** | receivables ÷ gross sales of the window × 90 | Receivables include VAT, so they are compared with VAT-inclusive sales |
| **DPO** | payables ÷ gross purchases of the window × 90 | Same reasoning on the supplier side |
| **DIO** | inventory ÷ cost of goods sold of the window × 90 | Inventory is net of VAT, like COGS |
| **CCC** (cash conversion cycle) | DSO + DIO − DPO | Days between paying suppliers and collecting from customers |

`is_full_window = 0` marks the first months, which lack 90 days of history.
DPO moves with the timing of the two monthly payment runs (10th and 25th).

## Income statement (`marts.mart_income_statement_monthly`)

| KPI | Accounts |
|---|---|
| Revenue | 707000 |
| Cost of goods sold | 607000 purchases + 603700 inventory variation |
| Gross margin | (revenue − COGS) ÷ revenue |
| Payroll | 641000 + 645000 |
| Operating expenses | 606100, 613200, 622600, 624100, 626000, 627000 |
| Bad debt | 654000 |
| EBITDA | gross profit − payroll − operating expenses − bad debt |
| Net income | EBITDA − interest (661100) + FX result (766000 − 666000) − income tax (695000) |

## Cash and liquidity

| KPI | Definition | Model |
|---|---|---|
| Operating cash flow | Bank movements except debt service | `mart_cash_flow_monthly` |
| Free cash flow | Operating cash flow (Arvel has no capital expenditure) | `mart_cash_flow_monthly` |
| Total liquidity | Cash + undrawn revolving facility | `mart_liquidity_monthly` |
| Net debt | Term loan outstanding − cash (negative = net cash) | `mart_liquidity_monthly` |
| Liquidity cover | Total liquidity ÷ average monthly operating outflows of the last 3 months | `mart_liquidity_monthly` |

## Customer risk (`marts.mart_customer_risk`, at the extract date)

| Indicator | Definition |
|---|---|
| Open / overdue exposure | Open invoice amounts, and the part past due date |
| Share of total AR | Customer open amount ÷ all open receivables (concentration) |
| Credit-limit use | Open amount ÷ credit limit |
| Days paid after due date | Amount-weighted, last 90 days vs the 90 days before; the difference is the delay trend |

**Risk level**
- **High**: at least 30 % of the exposure is overdue on a customer that weighs 5 % or more
  of receivables, or the payment delay worsened by 15 days or more.
- **Medium**: at least 10 % of the exposure is 90+ days overdue, the credit limit is
  exceeded, or 30 %+ is overdue on a smaller customer.
- **Low**: everything else.

Thresholds are dbt variables (`risk_overdue_share_threshold`, `risk_delay_increase_days`).

## Controls run on every build

Reconciliations (`dbt/tests/reconciliation`): every entry balances; trial balance is zero;
AR and AP sub-ledgers equal their control accounts; bank statement equals the bank
account; balance sheet balances; daily and monthly cash agree. KPI checks
(`dbt/tests/kpi`): CCC identity; plausible ranges; net income equals the change in
retained earnings. A dbt unit test pins the aging and settlement logic.
