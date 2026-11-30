# ADR 0006: Agents that read numbers, never invent them

- Status: accepted
- Date: 2026-11-30

## Context

A CFO office wants to ask questions in plain language and get a weekly treasury note.
LLMs are fluent but unreliable with numbers, can be manipulated through their inputs, and
the free LLM tier available here (Groq) allows only 8 000 tokens per minute per model.

## Decision

**Two agents built as LangGraph state machines** (`src/liquidity/agents/`):

| Agent | Graph | Output |
|---|---|---|
| SQL analyst (`liquidity ask`) | guard → select tables → write SQL → run (retry ≤ 3) → answer → grounding check (1 revision) | answer + SQL + rows |
| Forecaster (`liquidity brief`) | gather facts → screen news → draft → verify (1 revision) | weekly treasury note (FR/EN) |

**Numbers come from SQL, not from the model.** The analyst writes a query; the database
computes. The forecaster receives a fact pack built by fixed queries, with differences to
the base case precomputed so the model never subtracts.

**Layered safety**
1. Prompt-injection classifier (`llama-prompt-guard-2-86m`) on every question; refuses above 0.5.
2. `sqlguard` (sqlglot, T-SQL): one SELECT only, schemas `marts` and `forecast` only, no
   system catalogs, cross-database names, `INTO`, `EXEC`, `OPENROWSET`...
3. Read-only database login (`liq_agent_ro`): SELECT on two schemas, explicit DENY of
   writes; 30 s query timeout, 200-row cap. Even a query that slipped past layer 2
   could not write or read raw data.
4. News text is wrapped and declared as data; the screening prompt tells the model to
   ignore instructions inside it.

**Grounding check** (`grounding.py`): every figure in an answer or note is parsed with its
unit (k, M, %, French and English separators) and must match a value of the evidence
within the rounding shown. Ungrounded answers get one revision with the list of
offending figures; the remaining rate is logged.

**Token budget**: schema linking (a small model picks tables from a one-line index, then
only those tables' columns are sent), a client-side token window under Groq's limit,
`Retry-After` handling, low reasoning effort by default.

**Models (Groq free tier)**: `openai/gpt-oss-120b` writes SQL and notes;
`openai/gpt-oss-20b` selects tables and screens news; `qwen/qwen3.8-27b` is reserved as
an independent judge for the evaluation phase (another model family).

**Observability**: `audit.agent_runs` keeps question, SQL, answer, grounding verdict,
tokens and latency for every run; notes are stored in `forecast.treasury_notes` and as
Markdown files.

**Testability**: agents take an injectable SQL executor and fact source; tests drive them
with a scripted API (no network). The LLM client can record and replay responses
(cassettes) for deterministic regression runs.

## What the first live runs taught us

- Numeric grounding catches invented numbers but not **misattributed** ones: an early
  note quoted the naive benchmark's error as the production model's, and a customer's
  overdue share as a share of total receivables. Every figure existed in the facts.
  Fix at the source: one self-describing record per model, explicit key names
  (`overdue_as_share_of_this_customer_receivables`). Remaining risk is measured by an
  LLM judge in the evaluation suite (ADR 0007).
- A reasoning model can exhaust its completion budget on reasoning: notes were cut off
  at 2 500 tokens until the limit and the reasoning effort were adjusted.
- The parser must know that "3,3 mois" is 3.3 months, not 3.3 million.

## Consequences

- Typical cost per question: ~3 000 tokens, 5-30 s (rate-limit waits included); per note:
  ~7 000-12 000 tokens. The free tier supports a few hundred questions a day.
- Agents depend on the marts' documentation: the dbt YAML descriptions are the agent's
  semantic layer, so they are written for both humans and the model.
