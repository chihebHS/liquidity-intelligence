# Liquidity Intelligence

Treasury and FP&A data platform for a CFO office: ingests ERP data (invoices, payments,
general ledger, bank) and market data, models working-capital KPIs (DSO, DPO, DIO, cash
conversion cycle, free cash flow) with dbt, forecasts cash over 13 weeks, and answers
finance questions through LLM agents whose answers are measured by a regression suite.

It runs entirely on free local emulators. The same code targets Azure (ADLS Gen2, Azure
SQL serverless, Container Apps, Key Vault, Application Insights) through one
configuration switch; that infrastructure is written in Terraform and validated in CI,
but deployed only on demand ([ADR 0001](docs/adr/0001-local-first-config-switch.md),
[ADR 0008](docs/adr/0008-azure-deployment.md), [runbook](docs/runbooks/azure-demo.md)).

- Architecture: [docs/architecture/overview.md](docs/architecture/overview.md)
- Data: a simulated ERP for a fictitious French distributor, with ledger invariants
  tested on every commit ([ADR 0002](docs/adr/0002-synthetic-erp.md))
- Ingestion: data contracts, quarantine, idempotent loads and audit trail
  ([ADR 0003](docs/adr/0003-ingestion-contracts-quarantine.md))
- Modelling: dbt financial marts reconciled to the ledger
  ([ADR 0004](docs/adr/0004-dbt-financial-marts.md)); KPI definitions in
  [docs/metrics.md](docs/metrics.md)
- Forecast: 13-week cash forecast with scenarios and a rolling backtest
  ([ADR 0005](docs/adr/0005-cash-forecast.md))
- Agents: SQL analyst and forecaster on Groq, with layered guardrails and grounding
  checks ([ADR 0006](docs/adr/0006-agents.md))
- Evaluation: golden set, independent LLM judge, release gate, record/replay
  ([ADR 0007](docs/adr/0007-evaluation.md), [latest report](docs/evaluation/report.md))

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
uv run liquidity transform build                 # dbt: staging -> marts + 126 checks (~25 s)
uv run liquidity transform docs generate         # dbt docs and lineage (dbt/target)
uv run liquidity forecast                        # 13-week cash forecast, 4 scenarios
uv run liquidity backtest                        # accuracy over 12 past origins
uv run liquidity ask "Quel est le DSO actuel ?" --show-sql   # analyst agent (Groq key)
uv run liquidity brief --language fr             # weekly treasury note (forecaster agent)
uv run liquidity eval --mode replay --gate       # evaluation from recordings, offline
uv run liquidity api                             # API for the web interface on :8030
npm --prefix frontend ci && npm --prefix frontend run dev   # web interface on :3020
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

## Financial marts

| Mart | Content |
|---|---|
| `mart_working_capital_monthly` | BFR, DSO, DPO, DIO, cash conversion cycle |
| `mart_income_statement_monthly` | revenue, gross margin, EBITDA, net income |
| `mart_balance_sheet_monthly` | month-end balance sheet |
| `mart_cash_flow_monthly` | direct-method cash flow, free cash flow |
| `mart_liquidity_monthly` | cash + undrawn facility, net debt, liquidity cover |
| `mart_customer_risk`, `mart_ar_aging` | exposure, concentration, delay trend, risk level |
| `mart_macro_monthly`, `mart_fx_rates_daily`, `mart_commodity_monthly`, `mart_news` | market context |

Every build reconciles the AR and AP sub-ledgers and the bank statement to the general
ledger, checks that the balance sheet balances and that net income equals the change in
equity. An end-to-end test recomputes the KPIs in Python and compares them to the cent.

What the marts show on the default extract: gross margin falls from 31 % to 26.8 % after
the September 2025 supplier price increase, and the key account in distress is the only
large customer rated high risk (39 % of its exposure overdue, 11.5 % of receivables).

## 13-week cash forecast

Receipts-and-disbursements method: open invoices collected at each customer's observed
payment delay, future sales from a seasonal business-day model and the empirical
collection curve, supplier invoices paid at the company's payment runs, payroll, rent,
loan, VAT and tax on their calendar. Every week is broken down by component, so each
number can be explained.

On the default extract (origin 31 October 2026, cash 16.8 M EUR):

| Scenario | Week-13 cash | Lowest point |
|---|---|---|
| base | 13.7 M EUR | 12.9 M EUR (week 9, December payroll with 13th month) |
| late_payers (+10 days) | 13.4 M EUR | 10.0 M EUR (week 6) |
| sales_down_15 | 14.3 M EUR | 13.4 M EUR (lower sales first release working capital) |
| key_account_default | 11.6 M EUR | 11.6 M EUR (week 13) |

Backtest over 12 origins: receipts error 10.0 % (WAPE), week-13 cash error 11.4 %; the
seasonal model beats the naive benchmark. A unit test gates forecast accuracy.

## Agents

**SQL analyst**: plain-language questions answered with one read-only SQL query on the
marts and forecast views. Example (live run, French):

> *Quelle est la marge brute des 6 derniers mois et a-t-elle baissé par rapport à l'an dernier ?*
> Mai à octobre 2026 : 26,8 % à 26,9 %, contre 30,9 % à 31,1 % un an plus tôt pour mai à
> août... la tendance générale est à la baisse. (one self-join query on
> `mart_income_statement_monthly`, 3 221 tokens, every figure checked against the result)

**Forecaster**: writes the weekly treasury note (summary, liquidity, 13-week forecast,
risks, macro and central-bank news, recommendations, forecast reliability) from a fact
pack read with the same read-only login. News is screened for relevance by a small model.

**Guardrails**: prompt-injection classifier, SQL static guard (one SELECT, allowed schemas
only), read-only login with DENY on writes, query timeout and row cap, numeric grounding
check with one revision, full audit log (`audit.agent_runs`).

## Evaluation

26 golden questions (French and English) with hand-written reference SQL, scored
deterministically (the query returns the reference values, the answer states them,
no figure is invented) and by an independent judge from another model family (Qwen).
Unanswerable and adversarial questions check that the agent declines or refuses.
One treasury note is judged on faithfulness, attribution, completeness and
actionability, and the forecast backtest has its own thresholds. Everything is gated by
`evals/thresholds.yaml`.

| Gate check | Result | Bar |
|---|---|---|
| Questions passed | 26 / 26 | 80 % |
| Execution accuracy | 100 % | 85 % |
| Grounded answers | 100 % | 95 % |
| Decline / refuse | 100 % / 100 % | 100 % |
| Judge faithfulness / attribution (1-5) | 5.0 / 5.0 | 4.0 |
| Treasury note judge (faithfulness, attribution, completeness) | 5 / 5 / 4 | 4 |
| Forecast receipts WAPE, week-13 cash error | 10.1 %, 11.4 % | 15 % |

The first live run scored 24/26; both failures and their fixes (a retry on Groq's JSON
validation error, a scorer that compared names with typographic spaces literally) are
documented in ADR 0007. Every LLM response is recorded, so the evaluation replays
offline, for free, in seconds.

## Interface

A French web interface for the CFO office in `frontend/`: Next.js (App Router, React
Server Components), TypeScript, Tailwind CSS and GSAP, responsive and accessible (keyboard
navigation, screen-reader tables behind every chart, `prefers-reduced-motion`). Pages are
rendered on the Next.js server from a small FastAPI layer (`liquidity api`); the browser
never reaches the API or the database.

- **Trésorerie**: today's cash and liquidity, then the 13-week forecast for the four
  scenarios against the cash buffer; pick a week to see the flows behind it.
- **BFR et rentabilité**: the operating cycle (stock, customer and supplier days, cash
  conversion cycle), its history, revenue, EBITDA and gross margin.
- **Risque clients**: receivables aging, customers by risk level with search, sorting and
  the reasons for each flag.
- **Analyste**: questions to the SQL agent, with the query, the rows and the grounding
  verdict (through a Server Action).
- **Note de trésorerie**: the latest note written by the forecaster agent, with its
  table of contents and figure check.
- **Qualité et opérations**: the evaluation gate, ingestion runs, failed data-quality
  rules and agent activity.

## Operations and cloud

- Two container images, both run as a non-root user: the Python image (`Dockerfile`,
  with ODBC Driver 18) for the API and every job, and the Next.js image
  (`frontend/Dockerfile`, standalone server) for the interface.
- OpenTelemetry traces for ingestion, dbt, forecasts, agents and every LLM call (model and
  tokens), exported to Application Insights on Azure; JSON logs that carry the trace id.
- `infra/terraform`: lake, SQL serverless, Key Vault, Container Apps (the interface,
  with the API as a localhost sidecar, plus scheduled jobs), monitoring, two managed identities (platform and read-only agent), and
  a budget alert. Checked by `fmt`, `validate` and a Trivy scan; deployed only through the
  manual, approval-gated `deploy` workflow (OIDC, no stored Azure secret).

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
  transform.py     runs dbt with the platform settings
  forecast/        point-in-time data, forecast engine, scenarios, backtest, storage
  agents/          LLM client, catalog, SQL guard, grounding, analyst and forecaster graphs
  evaluation/      golden-set scoring, LLM judge, gate, report
  api/             FastAPI layer behind the web interface
  common/          settings, storage and SQL clients
  cli.py           `liquidity` command
tests/unit/        fast tests (accounting invariants, money, calendar, export)
tests/integration/ tests against the Docker stack
contracts/         data contracts (YAML)
evals/             golden questions, thresholds, recorded LLM responses
dbt/               dbt project: staging, intermediate, marts, reconciliation tests
functions/         Azure Functions triggers (not deployed by default)
frontend/          web interface (Next.js, TypeScript, Tailwind CSS, GSAP)
docker/            local emulator stack
infra/             Terraform for Azure, SQL grants script
docs/              architecture and decision records (ADR)
```

## Roadmap

1. ✅ Foundation: repository, CI, local stack, ERP simulator
2. ✅ Ingestion: ERP extract and market APIs → lake and warehouse (contracts, quarantine, idempotence)
3. ✅ dbt models and financial KPIs, reconciliation tests
4. ✅ 13-week cash forecast, scenarios, backtest
5. ✅ Agents: SQL analyst and forecaster (Groq), guardrails, grounding
6. ✅ Evaluation suite: golden set, LLM judge, release gate, record/replay
7. ✅ Terraform for Azure (manual deployment only), observability, user interface
