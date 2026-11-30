# Liquidity Intelligence

Treasury and FP&A data platform for a CFO office: ingests ERP data (invoices, payments,
general ledger, bank) and market data, models working-capital KPIs (DSO, DPO, DIO, cash
conversion cycle, free cash flow) with dbt, forecasts cash over 13 weeks, and answers
finance questions through LLM agents whose answers are measured by a regression suite.

It runs entirely on free local emulators. The same code targets Azure (ADLS Gen2, Azure
SQL serverless, Functions) through one configuration switch; that infrastructure is
written and validated but not deployed by default
([ADR 0001](docs/adr/0001-local-first-config-switch.md)).

- Architecture: [docs/architecture/overview.md](docs/architecture/overview.md)
- Data: a simulated ERP for a fictitious French distributor, with ledger invariants
  tested on every commit ([ADR 0002](docs/adr/0002-synthetic-erp.md))
- Ingestion: data contracts, quarantine, idempotent loads and audit trail
  ([ADR 0003](docs/adr/0003-ingestion-contracts-quarantine.md))

## Quickstart

Prerequisites: Docker Desktop, [uv](https://docs.astral.sh/uv/), Microsoft ODBC Driver
17 or 18 for SQL Server.

```bash
uv sync                                          # Python 3.11 venv + dependencies
uv run liquidity simulate                        # ERP extract -> data/erp/2026-10-31/
docker compose -f docker/compose.yaml up -d --wait
uv run liquidity bootstrap                       # lake containers, database, schemas, agent login
uv run liquidity doctor                          # connectivity check
uv run liquidity ingest erp                      # extract -> landing, bronze, raw SQL (~45 s)
uv run liquidity ingest market                   # ECB, FRED, Alpha Vantage, central bank news
uv run liquidity runs                            # audit trail of the latest runs
uv run pytest                                    # unit + integration tests
```

Copy `.env.example` to `.env` and add the free keys (Groq, FRED, Alpha Vantage). Without
them the corresponding sources are skipped and the agents are disabled.

To see the quarantine at work, generate an extract with defects:
`uv run liquidity simulate --anomaly-rate 0.001 --out data/erp-dirty`, then
`uv run liquidity ingest erp data/erp-dirty/2026-10-31`.

## Ingestion

| Source | Data | Cost |
|---|---|---|
| Simulated ERP | 12 tables, ~630 000 rows per extract | free |
| ECB Data Portal | EUR reference FX rates (USD, GBP, CHF) | free, no key |
| FRED | ECB deposit rate, Euribor 3M, French 10Y, euro HICP, euro high-yield, US 10Y, Brent, VIX | free key |
| Alpha Vantage | copper and aluminium prices | free key, 25 calls/day |
| ECB and Fed RSS | press releases and speeches | free, no key |

Each source is checked against a YAML data contract (`contracts/`). Invalid rows go to
quarantine with the broken rules; a bad extract is rejected as a whole; a table with more
than 5 % bad rows stops the run. Re-running is always safe. Azure Functions triggers
(`functions/`) wrap the same code for a scheduled cloud deployment.

## The simulated company

*Arvel Distribution SAS*: ~90 M EUR revenue, ~420 customers in 8 countries (EUR, USD,
GBP, CHF), ~140 suppliers, 180 employees, a term loan and an undrawn revolving facility.
Default extract: September 2023 to October 2026, ~80 000 sales invoices, ~380 000
general-ledger lines, generated in about 5 seconds.

| Table | Content |
|---|---|
| `chart_of_accounts` | French PCG accounts with statement and analytical category |
| `customers`, `suppliers` | master data, currencies, payment terms, credit limits |
| `ar_invoices`, `ar_receipts` | sales invoices and customer payments (instalments, write-offs) |
| `ap_invoices`, `ap_payments` | supplier invoices and payment runs |
| `gl_entries` | double-entry general ledger (VE, AC, BQ, PA, OD, AN journals) |
| `bank_accounts`, `bank_transactions` | bank statement, linked to receipts and payments |
| `fx_rates` | ERP daily reference rates |
| `credit_facilities` | term loan and revolving credit facility |

Planted events for the analysis: a key account in distress from April 2026 and supplier
price inflation from September 2025.

## Repository layout

```
src/liquidity/
  erp_simulator/   synthetic ERP: business processes, ledger, export, defect injection
  ingestion/       contracts, validation, lake, warehouse loader, audit, market sources
  common/          settings, storage and SQL clients
  cli.py           `liquidity` command
tests/unit/        fast tests (accounting invariants, money, calendar, export)
tests/integration/ tests against the Docker stack
contracts/         data contracts (YAML)
functions/         Azure Functions triggers (not deployed by default)
docker/            local emulator stack
docs/              architecture and decision records (ADR)
```

## Roadmap

1. ✅ Foundation: repository, CI, local stack, ERP simulator
2. ✅ Ingestion: ERP extract and market APIs → lake and warehouse (contracts, quarantine, idempotence)
3. dbt models and financial KPIs, data tests
4. 13-week cash forecast
5. Agents: SQL analyst and forecaster (Groq)
6. Evaluation suite in CI
7. Terraform for Azure (manual deployment only), observability, user interface
