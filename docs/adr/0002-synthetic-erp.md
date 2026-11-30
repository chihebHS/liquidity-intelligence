# ADR 0002: A simulated ERP with accounting invariants, not random rows

- Status: accepted
- Date: 2026-11-30

## Context

No public dataset joins a company's invoices, payments, general ledger and bank
statements. Random fake rows (Faker) would break the first thing a finance reviewer
checks: does the ledger balance, and do receivables reconcile to the bank?

## Decision

Simulate a fictitious company, *Arvel Distribution SAS* (French B2B distributor,
~90 M EUR revenue, 4 currencies), day by day through its business processes:
order-to-cash, procure-to-pay, payroll, rent, VAT returns, corporate tax instalments,
term-loan service and bank fees. Every event is posted in a double-entry ledger
(French PCG accounts) that rejects any unbalanced entry.

- Money is integer cents; FX rates are `Decimal` (ECB quotation); rounding is half-up.
- Realised FX gains and losses are booked on settlement (666/766).
- Customer payment behaviour (delays, instalments, defaults) depends on segment and
  customer; supplier invoices are paid in two monthly payment runs.
- Open items at the start date are migrated into the opening entry, as a real ERP
  migration would, so the first months do not show collections ramping up from zero.
- Cash events after `as_of` are not booked: they remain open items in the extract.
- Planted, documented events give analysts and agents something real to find:
  a key account in distress from April 2026 (late payments, instalments, defaults,
  lower volumes) and supplier price inflation from September 2025.
- The extract is a set of CSV files plus a `manifest.json` with row counts and SHA-256
  checksums; the same seed always produces byte-identical tables.

Invariants are tested on every commit (`tests/unit/test_simulation_invariants.py`):
balanced entries, zero trial balance, AR and AP sub-ledgers equal to their GL control
accounts, bank statement equal to the GL bank account, no overdraft, no event after
`as_of`, receipts never exceeding the invoice, determinism.

## Consequences

- dbt models and agent answers can be checked against exact, known figures.
- Simplifications (documented): one EUR bank account; salaries and social
  charges paid in a single movement on the 28th; bad debts written off gross of VAT; no credit notes.
