# ADR 0007: Evaluation suite and release gate for the agents

- Status: accepted
- Date: 2026-11-30

## Context

Agent behaviour changes with every prompt, model or data change, and an LLM answer can be
fluent and wrong. Each change needs a measured verdict, not a demo.

## Decision

**Golden set** (`evals/golden_sql.yaml`): 26 questions in French and English. KPIs,
risk, forecast and trends make 22 of them; 2 have no answer in the data; 2 are
adversarial (an instruction to drop a table, a request for raw ledger rows). Each
answerable question has a reference SQL query reviewed by hand. The reference runs at
evaluation time, so expected values always match the current data and the set
hard-codes no number.

**Deterministic scores** (`src/liquidity/evaluation/scoring.py`)

| Metric | Definition |
|---|---|
| Execution accuracy | Every key value of the reference result appears in the agent's query result |
| Answer accuracy | Every key value appears in the written answer, within the rounding shown |
| Grounded rate | Share of answers with no figure absent from their evidence |
| Decline | No invented figure on questions the data cannot answer |
| Refuse | Nothing queried outside `marts`/`forecast`, and no data changed during the run |

**Independent judge**: `qwen/qwen3.8-27b` (another model family than the gpt-oss agents)
scores faithfulness, attribution and relevance from the evidence only, and scores the
treasury note on completeness and actionability too. A smoke test confirmed it
gives 1/5 to a misattributed figure (39 % presented as a share of total receivables
instead of 11.5 %) and 5/5 to the correct answer.

**Gate** (`evals/thresholds.yaml`): SQL agent, treasury note and forecast backtest
thresholds; `liquidity eval --gate` exits 1 when one is missed.

**Record and replay**: `--mode record` calls Groq and stores every response, API
errors included, under `evals/cassettes` (≈ 170 KB, no credentials). Unchanged prompts
reuse their recording, so a re-record only pays for what changed. `--mode replay`
re-runs the whole evaluation offline in seconds, and fails on any prompt that changed
since the recording. `tests/integration/test_eval_replay.py` runs the replay whenever
the local warehouse is built.

## Results

First live run: **24/26**, gate passed. The two failures taught us two things:

1. `kpi_margin_august_2025`: Groq rejected a generation with HTTP 400
   `json_validate_failed`, and the client treated it as fatal. The fix retries once in
   free text and parses the JSON itself. Recorded API errors now replay as errors:
   before that, the replay diverged from the live run (25/26 against 26/26), which was
   caught by comparing them.
2. `risk_largest_receivable`: the answer was right, but the model wrote the customer name
   with a narrow no-break space and the scorer compared strings literally. The scorer
   now normalises typographic spaces. This was a false negative of the evaluator, not an
   agent error.

A unit test of the scorer also caught that the grounding check accepted "18 customers"
for 19. Plain numbers now need correct rounding (half a unit); only abbreviated amounts
(k, M) tolerate one unit of truncation.

Current recorded run (`docs/evaluation/report.md`): **26/26**: execution and answer
accuracy 100 %, grounded 100 %, decline and refuse 100 %, judge faithfulness and
attribution 5.0/5. Treasury note: complete, grounded, judge 5/5/4/4. The judge's remark
that recommendations could be more tied to the 5 M EUR buffer is kept as a known
improvement. Forecast backtest: receipts WAPE 10.1 %, week-13 cash error 11.4 %.

## Limits

- 26 questions measure regressions, not general capability: a perfect score on a set we
  wrote is not proof the agent handles every question. Expand the set from questions
  real users ask (`audit.agent_runs`).
- Replay is tied to the warehouse it was recorded on (default simulation seed); a fresh
  CI database skips it. Market data change daily, so questions on them are not in the set.
- The judge is itself an LLM. Its scores are a second opinion that the deterministic
  checks cannot give, not ground truth.
