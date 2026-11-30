# ADR 0004: dbt on SQL Server for financial KPIs, ledger as the source of truth

- Status: accepted
- Date: 2026-11-30

## Context

The KPIs a CFO reads (DSO, BFR, cash flow, liquidity) must be reproducible, reviewable
and identical wherever they are shown: dashboards, the analyst agent, the forecaster.

## Decision

- **dbt (`dbt-sqlserver`)** on the same engine locally (SQL Server 2022) and on Azure
  (Azure SQL Database). Layers: `staging` (views, one per source table, renaming and the
  current-extract filter), `intermediate` (calendar, monthly account balances, daily
  flows, settlements), `marts` (tables read by people and agents).
- **The general ledger is the source of truth** for balances and P&L. Sub-ledgers (AR, AP)
  and the bank statement give the detail and are reconciled to the ledger by tests that
  fail the build.
- **Snapshots, not merges**: raw tables keep every ERP extract; staging selects the extract
  in force (latest as-of date, then latest load). Reprocessing an old extract is a
  re-run, not a data repair.
- **One definition per KPI**, documented in `docs/metrics.md` and in the model YAML (the
  agent will receive the same text). The same KPIs are recomputed independently in
  Python in an end-to-end test, to the cent.
- **Opt-in to the adapter's transactional behaviour** (`dbt_sqlserver_use_dbt_transactions`):
  a failed model leaves the previous version in place.
- French public holidays are a dbt seed generated from the simulator's calendar, so
  business-day logic is the same everywhere.

## Consequences

- `liquidity transform build` rebuilds everything (≈ 25 s on 630 000 rows) and runs 126
  checks; a reconciliation gap stops the build instead of reaching a report.
- The ERP extract is the only source of ledger data; quarantined rows at ingestion can
  break the AR reconciliation on purpose: the gap must be explained before KPIs are used.
- Known adapter limitation: a failing dbt unit test can leave `*__dbt_tmp` objects behind;
  they are dropped before re-running.
