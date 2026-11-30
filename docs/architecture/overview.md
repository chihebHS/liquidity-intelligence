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
| Sources | ERP simulator; Alpha Vantage, FRED, ECB APIs | same | ERP done |
| Ingestion | Python jobs, Azure Functions Core Tools | Azure Functions (timer, Durable) | planned |
| Lake (landing / bronze / quarantine) | Azurite | ADLS Gen2 | containers ready |
| Contracts and quality | Pydantic contracts, quarantine, manifest checks | same | planned |
| Warehouse | SQL Server 2022 container | Azure SQL Database serverless (free offer) | schemas ready |
| Modelling | dbt (`dbt-sqlserver`): staging → intermediate → marts | same, Container Apps job | planned |
| Forecast | statsforecast 13-week baseline + scenarios | same | planned |
| Agents | LangGraph; SQL analyst (read-only marts), forecaster | same | planned |
| LLM | Groq free tier (OpenAI-compatible API) | same | config ready |
| Evaluation | pytest golden set, numeric tolerance, backtest MAPE, LLM judge | CI gate | planned |
| Observability | structured logs, OpenTelemetry | Application Insights | planned |
| Security | read-only agent login, secrets in `.env` | Managed identity, Key Vault, Entra auth | partial |

## Warehouse schemas

- `raw`: ERP and market data as loaded, one table per source table.
- `staging`, `intermediate`: dbt cleaning and business logic.
- `marts`: KPIs and facts exposed to users and agents (the agent login can only read here).
- `audit`: ingestion runs, data-quality results, agent query log.
