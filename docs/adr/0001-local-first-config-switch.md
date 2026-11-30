# ADR 0001: Local-first stack, switched to Azure by configuration

- Status: accepted
- Date: 2026-11-30

## Context

This is a portfolio project with no running budget. It must still be deployable on
real Azure services, without forking the code into "local" and "cloud" versions.

## Decision

- Every external dependency is reached through a protocol that has a free local
  implementation and an Azure implementation:
  - Blob API: Azurite ↔ ADLS Gen2
  - T-SQL over ODBC: SQL Server 2022 container ↔ Azure SQL Database (serverless, free offer)
  - OpenAI-compatible chat API: Groq free tier ↔ any other provider (Azure OpenAI, Ollama)
- One settings object (`liquidity.common.config.Settings`) is the only place that knows
  the environment. `LIQ_ENV=local|azure` selects endpoints and authentication.
- On Azure, storage and SQL authenticate with managed identity (Entra ID), never keys.
- The Azure infrastructure is written in Terraform and validated in CI, but deployed
  only by a manual workflow (`workflow_dispatch`). Nothing runs in Azure by default.

## Consequences

- Development, tests and CI cost nothing.
- Emulator gaps must be kept in mind: Azurite has no hierarchical namespace (code uses the
  Blob API, which ADLS Gen2 also serves); SQL Server and Azure SQL differ on a few
  server-level features (logins, `EXECUTE AS LOGIN`), so the read-only agent identity is
  created by `liquidity bootstrap` locally and by Terraform on Azure.
