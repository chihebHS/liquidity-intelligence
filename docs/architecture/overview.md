# Architecture overview

## Business problem

A CFO and a treasurer need two answers every week: **how much cash will we have over the
next 13 weeks, and what puts it at risk?** The platform joins internal ERP data
(receivables, payables, ledger, bank) with external market and macro data (FX, rates,
inflation, news), models the working-capital KPIs, forecasts cash, and lets finance users
ask questions in plain language to agents whose answers are checked by an evaluation suite.

## Data life cycle

| Stage | Local (free) | Azure (Terraform, deployed manually) | Status |
|---|---|---|---|
| Sources | ERP simulator; ECB, FRED, Alpha Vantage, ECB/Fed RSS | same | done |
| Ingestion | `liquidity ingest` CLI | Container Apps jobs (Functions app kept as an alternative) | done |
| Lake (landing / bronze / quarantine) | Azurite | ADLS Gen2 | done |
| Contracts and quality | YAML contracts, quarantine, manifest checks, quality gate | same | done |
| Warehouse | SQL Server 2022 container | Azure SQL Database serverless (free offer) | done |
| Modelling | dbt (`dbt-sqlserver`): staging → intermediate → marts | same, Container Apps job | done |
| Forecast | receipts-and-disbursements engine, 4 scenarios, rolling backtest (`forecast` schema) | same | done |
| Agents | LangGraph; SQL analyst (read-only marts), forecaster (treasury note) | same | done |
| LLM | Groq free tier: gpt-oss-120b, gpt-oss-20b, prompt guard; Qwen as judge | same | done |
| Evaluation | 26-question golden set, deterministic scores, Qwen judge, backtest; record/replay | gate (`liquidity eval --gate`) | done |
| Observability | JSON logs with trace ids, OpenTelemetry spans (GenAI conventions) | Application Insights, Log Analytics | done |
| Security | read-only agent login, SQL guard, prompt-injection classifier, secrets in `.env` | two managed identities, Key Vault, Entra-only SQL | done (Azure not deployed) |
| Interface | Next.js web app (`frontend/`) over FastAPI (`liquidity api`) | Container App (web + API sidecar), scale to zero | done |

## Warehouse schemas

- `raw`: ERP and market data as loaded, one table per source table.
- `staging`, `intermediate`: dbt cleaning and business logic.
- `marts`: KPIs and facts exposed to users and agents (the agent login can only read here).
- `forecast`: forecast runs, weekly cash by scenario and component, backtest metrics.
- `audit`: ingestion runs, data-quality results, agent query log.
