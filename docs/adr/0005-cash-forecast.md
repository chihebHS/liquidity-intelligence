# ADR 0005: 13-week cash forecast, receipts and disbursements, backtested

- Status: accepted
- Date: 2026-11-30

## Context

The 13-week cash forecast is the treasurer's core tool: it must be accurate enough to
act on, and above all explainable ("why does cash drop in week 9?"). A black-box time
series on the bank balance would be neither.

## Decision

**Direct method, component by component** (`src/liquidity/forecast/engine.py`):

| Component | Rule |
|---|---|
| Open receivables | Due date + customer's amount-weighted payment delay over 180 days, shrunk toward the segment mean (5 pseudo-observations). Items already later than usual: spread over the next 2 weeks. 90+ days overdue: historical recovery rate. |
| Sales not yet invoiced | Gross sales per business day: recent level (13 weeks) × monthly seasonal index (last 12 months); French business calendar. Turned into receipts with the empirical collection curve (6-18 month-old invoices). |
| Open payables | Payment run before due date (company policy: 10th and 25th). |
| Future purchases | Purchases-to-sales ratio (13 weeks) × forecast sales, average supplier terms, same policy. |
| Recurring flows | Payroll (28th, 13th month learnt from last December), rent (quarterly), loan instalment (5th), VAT (19th, mean of the last 3 returns), corporate tax instalments (15th of Mar/Jun/Sep/Dec), bank fees. |

**Scenarios**: `base`, `late_payers` (+10 days for everyone), `sales_down_15`,
`key_account_default` (largest debtor pays half its open items 60 days late and stops
ordering). Each run stores weekly totals per category *and* per component, so every
number can be explained.

**Point-in-time data**: `History.snapshot(origin)` exposes only what was known at the
origin (invoices issued, receipts received, bank balance). Backtests cannot look ahead.

**Backtest and benchmark**: 12 rolling origins, 4 weeks apart, each forecast compared
with the bank statement over the following 13 weeks. The seasonal model is kept only
because it beats a naive benchmark (recent average sales per business day).

| Model | Receipts WAPE | Payments WAPE | Week-13 cash error | Bias (week 13) |
|---|---|---|---|---|
| seasonal | 10.0 % | 14.1 % | 11.4 % | +0.58 M EUR |
| naive | 10.8 % | 15.6 % | 11.9 % | +0.51 M EUR |

(default extract, 12 origins from September 2025 to August 2026)

A unit test replays the backtest on a small simulated company and fails if accuracy
degrades by more than ~20 % from its baseline: forecast changes are gated like code.

No forecasting library is used: the components are simple, auditable rules, and
`statsforecast` or similar packages would add weight without beating the benchmark here.

## Findings worth knowing

- **The forecast is optimistic by about 0.5 M EUR at week 13** on average. The largest
  miss (origin 27 September 2025, +3.9 M EUR) comes from the supplier price increase that
  month: the purchases-to-sales ratio is estimated on the previous 13 weeks and lags a
  regime change. A treasurer would override it; the forecaster agent will be told.
- **Lower sales raise short-term cash**: in `sales_down_15`, week-13 cash is higher than
  in `base`, because Arvel pays suppliers (~45 days) faster than customers pay it (~60+
  days). A sales slowdown first releases working capital. This is economically right
  and a classic trap in cash planning.

## Consequences

- `liquidity forecast` writes a run to the `forecast` schema (all scenarios);
  `liquidity backtest` writes metrics; `v_latest_*` views serve users and agents
  (read-only).
- Simplifications: one currency (EUR) for cash, no capital expenditure, VAT forecast as an
  average rather than from the open VAT position.
