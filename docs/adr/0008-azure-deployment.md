# ADR 0008: Azure deployment, observability and interface

- Status: accepted
- Date: 2026-11-30

## Context

The platform must be deployable on Azure like a production system, but it is a portfolio
project with no running budget: nothing may stay deployed by default.

## Decision

**Infrastructure as code** (`infra/terraform`, azurerm 4.x), deployed only on demand
(the manual `deploy` workflow with an approval gate, or `terraform apply`). It is checked
on every change by the `infra` workflow: `fmt`, `validate` and a Trivy misconfiguration
scan.

| Component | Azure service | Why this one |
|---|---|---|
| Lake | Storage account with hierarchical namespace (ADLS Gen2), shared keys disabled | Same Blob API as Azurite |
| Warehouse | Azure SQL Database serverless (GP_S_Gen5_2, 0.5-2 vCores, auto-pause after 60 min) | Same engine as the local SQL Server; costs nothing while paused |
| Secrets | Key Vault (RBAC); Container Apps read them through the platform identity | No secret in app settings or in Git |
| Interface | Container App, scale to zero, health probe | Pay only while someone uses it |
| Scheduled work | Container Apps jobs: market data (weekdays), weekly pipeline (dbt, forecast, backtest, note), ERP ingestion (on demand) | One image for everything; no always-on compute |
| Monitoring | Log Analytics (0.5 GB/day cap) and Application Insights | Traces and JSON logs |
| Network | VNet with the Container Apps subnet; service endpoints to the lake, Key Vault and SQL; those three deny every other network (SQL no longer admits "all Azure services") | Least exposure at zero cost (private endpoints would cost ~7 EUR/month each) |
| Cost control | Resource-group budget with e-mail alerts at 50 %, 90 % and 100 % (forecast) | Guardrail for a student credit |

**Identities**: two user-assigned managed identities, the same split as locally. The
*platform* identity writes: blob contributor on the lake, secrets reader, and `db_owner`
granted by script. The *agent* identity can only read the `marts` and `forecast`
schemas. Azure SQL accepts Entra ID authentication only. The connection strings select
the identity by its client id.

**Container Apps jobs instead of Azure Functions for the deployment.** One image, one
compute model and cron schedules cover every workload. The `functions/` app, with its
timer and blob triggers, stays as an alternative packaging of the same code, tested for
registration but not deployed by this stack. That keeps the deployed footprint
minimal.

**Observability**: OpenTelemetry spans around ingestion, dbt, forecasts, agents and every
LLM call, following the GenAI semantic conventions (model, input and output tokens).
They are exported to Application Insights when its connection string is present and are
no-ops otherwise. Logs are JSON lines carrying the trace id, so a log line and its trace
can be joined.

**Interface**: Next.js (App Router, React Server Components, TypeScript, Tailwind CSS,
GSAP), in French, for the CFO office; it replaced a first Streamlit version. Pages:
treasury and the 13-week forecast by scenario, working capital and margin, customer risk,
the analyst agent, the treasury note, and data quality and operations. Pages render on
the Next.js server from a FastAPI layer (`liquidity api`); on Azure both run in one
Container App, the API as a sidecar reachable only on localhost. Business data is read
with the read-only agent login; only the operations page reads the audit schema.

## Estimated cost (francecentral, list prices, order of magnitude)

| Item | Idle month | One-day demo |
|---|---|---|
| Azure SQL serverless (auto-paused; storage 32 GB) | ~4 EUR storage | ~1 EUR compute |
| Container Apps (scale to zero, free monthly grant) | 0 | ~0 |
| Storage, Key Vault, Log Analytics (capped) | < 1 EUR | < 0.5 EUR |
| **Total** | **~5 EUR if left deployed** | **< 2 EUR** |

Hence the default: deploy for a demo, then `terraform destroy`.

## Consequences

- `terraform validate` passes. A plan needs Azure credentials and has not been run from
  this repository yet. The first real `apply` will surface subscription-specific limits
  (regions allowed for students, SQL serverless quotas).
- Database users for the managed identities need a one-off T-SQL script
  (`infra/sql/grant_managed_identities.sql`): Terraform's azurerm provider cannot create
  contained database users.
- The first CI run of the Trivy scan flagged the lake and Key Vault as open to all
  networks (AZU-0012, AZU-0013, critical): fixed with the network design above. The
  deployer's IP (workstation or CI runner) is the only other address allowed, so that
  Terraform can create containers and secrets.
- The Windows Terraform binary on the development machine could not start its provider
  plugins (most likely the antivirus). Validation runs in the official
  `hashicorp/terraform` container and in CI.
