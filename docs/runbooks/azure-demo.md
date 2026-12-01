# Runbook: Azure demo deployment

The platform runs for free on local emulators. Azure is deployed only to demonstrate the
cloud path, then destroyed. Expected cost of a one-day demo: under 1 EUR (see the cost
table in ADR 0008). A budget alert is created with the stack.

## 0. Prerequisites (once)

- Azure subscription. Azure for Students works but limits regions twice: a policy lists
  the allowed regions (`az policy assignment list`), and Azure SQL refuses student
  subscriptions in some of them. Check SQL before choosing `location`:
  `az rest --method get --url "https://management.azure.com/subscriptions/<id>/providers/Microsoft.Sql/locations/<region>/capabilities?api-version=2021-11-01&include=supportedEditions" --query status`
  must say `Available`. The full demo was run in `spaincentral` on December 1, 2026.
- Azure CLI, logged in: `az login`.
- The application image published by the `image` workflow:
  `ghcr.io/<owner>/liquidity-intelligence:<tag>` (make the package public, or add
  registry credentials to the container apps).

## 1. Deploy

From a workstation:

```bash
cd infra/terraform
cp terraform.tfvars.example terraform.tfvars      # image, budget start, alert e-mail
export TF_VAR_groq_api_key=...                    # API keys go to Key Vault, never to disk
export TF_VAR_fred_api_key=...
export TF_VAR_alpha_vantage_api_key=...
export TF_VAR_deployer_ip_ranges="[\"$(curl -s https://api.ipify.org)\"]"  # firewalls deny all else
terraform init
terraform apply
```

Or from GitHub: **Actions → deploy → Run workflow → plan**, then **apply**. The
workflow authenticates with OpenID Connect. Its setup is a one-time step:

1. Create an app registration with a federated credential for the repository's
   `azure-demo` environment, and give it *Contributor* and *User Access Administrator*
   on the subscription. The stack creates role assignments.
2. Repository variables: `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`,
   `BUDGET_START` (e.g. `2026-12-01`), `ALERT_EMAILS` (`["you@example.com"]`),
   `TFSTATE_RESOURCE_GROUP`, `TFSTATE_STORAGE_ACCOUNT`.
3. Repository secrets: `GROQ_API_KEY`, `FRED_API_KEY`, `ALPHA_VANTAGE_API_KEY`.
4. Environment `azure-demo` with a required reviewer, so that nothing is applied or
   destroyed without approval.

## 2. Database access for the managed identities (once per deployment)

Azure SQL uses Entra ID only: no passwords. Connect to the `liquidity` database as the
SQL administrator (portal query editor, or `sqlcmd -G`) and run
`infra/sql/grant_managed_identities.sql`, after replacing the identity names with the
`platform_identity` and `agent_identity` outputs. The agent identity can only read the
`marts` and `forecast` schemas, exactly like the local `liq_agent_ro` login.

## 3. Load data

```bash
RG=$(terraform output -raw resource_group)
# ERP extract: upload a folder (CSV files first, manifest.json last) to the erp-drop container
az storage blob upload-batch --auth-mode login --account-name $(terraform output -raw storage_account) \
  -d erp-drop --destination-path 2026-10-31 -s ../../data/erp/2026-10-31
az containerapp job start -g $RG -n $(terraform output -raw erp_ingest_job)
# market data, models, forecast and note: run the scheduled jobs once now
az containerapp job start -g $RG -n caj-<name>-market-daily
az containerapp job start -g $RG -n caj-<name>-weekly-pipeline
```

Every job starts with `liquidity bootstrap`, which creates the missing warehouse schemas
(idempotent). The grants script creates the two schemas the agent reads, so it can run
on an empty database.

Open `terraform output -raw ui_url`. The interface scales to zero; its first start pulls
the Python image (about 500 MB, several minutes), so a new revision can be scaled back to
zero before it ever starts. For a demo, keep one replica while you test:
`az containerapp update -g $RG -n <ui app> --min-replicas 1`.

## 4. Observe

- Application Insights → Transaction search: one trace per job or question, with the
  ingestion, dbt, agent and `llm.chat` spans (model, input and output tokens).
- Log Analytics: JSON logs from every container (`ContainerAppConsoleLogs_CL`).
- `audit.*` tables and the *Qualité et opérations* page of the interface.

## 5. Destroy

```bash
terraform destroy
```

Or **Actions → deploy → destroy**. Check that the resource group is gone in the portal.
Key Vault is purged on destroy (`purge_soft_delete_on_destroy`), so a new deployment can
reuse the names.
