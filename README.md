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

## Quickstart

Prerequisites: Docker Desktop, [uv](https://docs.astral.sh/uv/), Microsoft ODBC Driver
17 or 18 for SQL Server.

```bash
uv sync                                          # Python 3.11 venv + dependencies
uv run liquidity simulate                        # ERP extract -> data/erp/2026-10-31/
docker compose -f docker/compose.yaml up -d --wait
uv run liquidity bootstrap                       # lake containers, database, schemas, agent login
uv run liquidity doctor                          # connectivity check
uv run pytest                                    # unit + integration tests
```

Optional: copy `.env.example` to `.env` and add a free Groq API key to enable the agents.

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
  erp_simulator/   synthetic ERP: business processes, ledger, export
  common/          settings, storage and SQL clients
  cli.py           `liquidity` command
tests/unit/        fast tests (accounting invariants, money, calendar, export)
tests/integration/ tests against the Docker stack
docker/            local emulator stack
docs/              architecture and decision records (ADR)
```

## Roadmap

1. ✅ Foundation: repository, CI, local stack, ERP simulator
2. Ingestion: ERP extract and market APIs → lake (contracts, quarantine, idempotence)
3. dbt models and financial KPIs, data tests
4. 13-week cash forecast
5. Agents: SQL analyst and forecaster (Groq)
6. Evaluation suite in CI
7. Terraform for Azure (manual deployment only), observability, user interface
