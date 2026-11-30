# ADR 0003: Contract-driven ingestion with quarantine, idempotence and audit

- Status: accepted
- Date: 2026-11-30

## Context

Finance numbers are only useful if they can be trusted and explained. The ingestion layer
must stop bad data before it reaches the KPIs, without stopping the whole platform
because of a handful of bad rows, and it must be safe to re-run at any time.

## Decision

**Data contracts as YAML** (`contracts/erp.yaml`, `contracts/market.yaml`): column types,
mandatory fields, patterns, enumerations, bounds, primary keys, references between tables
and named row checks (`gross = net + VAT`, `due date ≥ issue date`, `nothing after the
extract date`...). The warehouse DDL is generated from the same contract.

**Two levels of failure**

| Problem | Reaction |
|---|---|
| Bad manifest, checksum mismatch, missing table or column, incompatible schema version | The extract is rejected; nothing is loaded; the run is logged as failed |
| A row breaks a rule | The row goes to quarantine with the list of broken rules; the rest loads |
| More than 5 % of a table quarantined | Quality gate: the run fails (a broken export, not a few bad rows) |

Values are never silently fixed. Decimal values with more digits than the contract allows
are rejected rather than truncated. Exact duplicate rows are collapsed and counted;
conflicting rows sharing a key are all quarantined.

**Referential integrity by cascade**: tables are validated parents first and references
are checked against the parents' *valid* rows, so a receipt whose invoice was quarantined
is quarantined too. The warehouse never holds orphans.

**Lake layout**: `landing` keeps the untouched source payloads (always, even for rejected
extracts, for forensics and replay); `bronze` holds typed, valid rows as Parquet;
`quarantine` holds rejected rows with their reasons.

**Idempotence**
- ERP: each extract is a full snapshot identified by a content fingerprint (hash of its
  files' checksums). A fingerprint already loaded is skipped; `--force` replaces the
  extract's partition (`_extract_id`) in one transaction.
- Market: incremental from the warehouse watermark minus a look-back window (revisions);
  upsert on the contract's primary key.

**Audit**: `audit.ingestion_runs` (one row per run, whatever the outcome),
`audit.ingestion_tables` (counts per dataset) and `audit.dq_results` (failed rows per rule).

**External APIs**: retries with exponential backoff on 429/5xx and network errors,
`Retry-After` honoured, OS trust store for TLS (works behind inspection proxies), API keys
redacted from every error message, and a daily call budget for Alpha Vantage.

## Source changes found while building

- Alpha Vantage moved `NEWS_SENTIMENT` to its paid tier. News now comes from the official
  ECB and Federal Reserve RSS feeds (free, stable, the announcements a treasurer watches);
  Alpha Vantage provides copper and aluminium prices, the cost drivers of Arvel's goods.
- GDELT was evaluated and rejected: persistent HTTP 429 throttling from a single client.
- FRED monthly averages carry up to 14 decimals: the contract keeps them unrounded.

## Consequences

- Every number in the warehouse can be traced to a run, an extract and a source file.
- Quarantine cascades can remove more rows than the defects themselves (for example, all
  invoices of a customer whose master record is invalid). This is intended and visible in
  `audit.dq_results`, and reconciliation checks in dbt will expose the gap.
