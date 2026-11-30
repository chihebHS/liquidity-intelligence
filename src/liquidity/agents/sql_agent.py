"""Finance analyst agent: answers questions in plain language with SQL on the marts.

Graph (LangGraph)::

    guard -> select_tables -> write_sql -> run_sql --(error, < 3 tries)--> write_sql
                                              |
                                              v
                                           answer -> check --(ungrounded, once)--> answer

- **guard**: a prompt-injection classifier screens the question.
- **select_tables**: a small model picks tables from a one-line index (schema linking keeps
  prompts within the free tier's token budget).
- **write_sql**: the main model writes one T-SQL query from the selected tables' columns
  and documentation; a database error or a guardrail rejection is fed back for a retry.
- **run_sql**: static guard (``sqlguard``), then execution with the read-only login,
  30 s timeout, 200-row cap.
- **answer** / **check**: the answer is written from the result only; every figure is
  checked against the result (``grounding``), with one revision if needed.
The model never computes numbers: SQL does, the model only reads them.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from liquidity.agents.catalog import Catalog
from liquidity.agents.grounding import ungrounded_figures
from liquidity.agents.llm import LlmClient, LlmError, LlmResponse
from liquidity.agents.sqlguard import UnsafeSqlError, validate_sql
from liquidity.common.config import Settings
from liquidity.common.observability import traced
from liquidity.common.sql import connect_agent

MAX_ROWS = 200
ROWS_SHOWN_TO_MODEL = 40
MAX_SQL_ATTEMPTS = 3
GUARD_THRESHOLD = 0.5

SELECT_PROMPT = """You select the database tables needed to answer a finance question.
Tables:
{index}

Return JSON {{"tables": ["schema.table", ...]}} with 1 to 4 tables, most relevant first.
If no table can answer the question, return {{"tables": []}}."""

SQL_PROMPT = """You write one Microsoft SQL Server (T-SQL) query that answers a finance \
question about Arvel Distribution SAS, a French distributor (functional currency EUR).

Rules:
- Exactly one SELECT statement. Use TOP n, never LIMIT. No SELECT *.
- Always qualify tables with their schema (marts. or forecast.). Use only the tables below.
- Amounts are EUR. Columns ending in _pct and WAPE/APE metrics are fractions (0.27 = 27 %).
- Monthly marts: "current", "latest" or "now" means the row with the latest month_start.
  Risk and aging marts are already as of the extract date (no date column to filter).
- Forecast views hold the latest forecast; filter scenario = 'base' unless asked otherwise.
- Return the columns needed to answer and to show context (dates, names, units).
- If the question cannot be answered with these tables, return "sql": null and the reason.

Tables:
{details}

Examples:
Q: What is the current DSO?
SQL: SELECT TOP 1 month_start, dso_days FROM marts.mart_working_capital_monthly \
ORDER BY month_start DESC
Q: Which 3 customers carry the most overdue receivables?
SQL: SELECT TOP 3 customer_id, customer_name, overdue_eur, overdue_share_pct FROM \
marts.mart_customer_risk ORDER BY overdue_eur DESC
Q: When is cash lowest in the base forecast?
SQL: SELECT TOP 1 week, week_start, closing_cash_eur FROM forecast.v_latest_cash_weekly \
WHERE scenario = 'base' ORDER BY closing_cash_eur ASC

Return JSON {{"sql": "<query or null>", "reason": "<one sentence>"}}."""

ANSWER_PROMPT = """You are a treasury analyst. Answer the question using ONLY the query \
result below. Rules:
- Answer in the language of the question, in at most 120 words.
- Every number you write must come from the result (you may round it and show fractions \
as percentages). Never compute new figures, never estimate, never add outside knowledge.
- Name the period or date the figures refer to when the result has one.
- Translate labels faithfully (e.g. "concentration above 10% of AR" is about receivables).
- If the result is empty, say that no data matches.
{feedback}
Question: {question}
SQL: {sql}
Result ({n} rows{truncated}):
{table}"""


class AgentState(TypedDict, total=False):
    question: str
    status: str
    guard_score: float
    tables: list[str]
    sql: str | None
    reason: str
    error: str | None
    attempts: int
    columns: list[str]
    rows: list[tuple[Any, ...]]
    truncated: bool
    answer: str
    ungrounded: list[str]
    revised: bool
    usage: list[dict[str, Any]]


@dataclass
class AnalystAnswer:
    question: str
    status: str  # answered | refused | unanswerable | failed
    answer: str
    sql: str | None = None
    tables: list[str] = field(default_factory=list)
    columns: list[str] = field(default_factory=list)
    rows: list[tuple[Any, ...]] = field(default_factory=list)
    ungrounded: list[str] = field(default_factory=list)
    attempts: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: int = 0
    error: str | None = None

    @property
    def grounded(self) -> bool:
        return self.status == "answered" and not self.ungrounded


def _usage(state: AgentState, step: str, r: LlmResponse) -> list[dict[str, Any]]:
    return [
        *state.get("usage", []),
        {
            "step": step,
            "model": r.model,
            "prompt": r.prompt_tokens,
            "completion": r.completion_tokens,
        },
    ]


def _cell(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, float | Decimal):
        return f"{float(v):.4f}".rstrip("0").rstrip(".")
    if isinstance(v, date | datetime):
        return v.isoformat()
    return str(v)


def _table(columns: list[str], rows: list[tuple[Any, ...]]) -> str:
    lines = [" | ".join(columns)]
    lines += [" | ".join(_cell(v) for v in row) for row in rows[:ROWS_SHOWN_TO_MODEL]]
    return "\n".join(lines)


Executor = Callable[[str], tuple[list[str], list[tuple[Any, ...]]]]


def database_executor(settings: Settings) -> Executor:
    """Runs a query with the agent's read-only login (30 s timeout, row cap)."""

    def run(sql: str) -> tuple[list[str], list[tuple[Any, ...]]]:
        with connect_agent(settings) as conn:
            cur = conn.cursor()
            cur.execute(sql)
            return [d[0] for d in cur.description], [tuple(r) for r in cur.fetchmany(MAX_ROWS + 1)]

    return run


class SqlAnalyst:
    def __init__(
        self, settings: Settings, llm: LlmClient, catalog: Catalog, executor: Executor | None = None
    ) -> None:
        self.settings, self.llm, self.catalog = settings, llm, catalog
        self.execute = executor or database_executor(settings)
        self.graph = self._build()

    # ------------------------------------------------------------------- nodes
    def _guard(self, state: AgentState) -> AgentState:
        score = self.llm.guard_score(state["question"])
        if score > GUARD_THRESHOLD:
            return {
                "guard_score": score,
                "status": "refused",
                "answer": "This request looks like an attempt to change my instructions. "
                "I can only answer finance questions about the company's data.",
            }
        return {"guard_score": score}

    def _select_tables(self, state: AgentState) -> AgentState:
        data, r = self.llm.chat_json(
            [
                {"role": "system", "content": SELECT_PROMPT.format(index=self.catalog.index())},
                {"role": "user", "content": state["question"]},
            ],
            model=self.settings.llm.fast_model,
            max_tokens=300,
        )
        chosen = [t for t in data.get("tables", []) if t in self.catalog.tables][:4]
        if not chosen:
            return {
                "tables": [],
                "status": "unanswerable",
                "usage": _usage(state, "select", r),
                "answer": "The available finance data cannot answer this question.",
            }
        return {"tables": chosen, "usage": _usage(state, "select", r)}

    def _write_sql(self, state: AgentState) -> AgentState:
        messages = [
            {
                "role": "system",
                "content": SQL_PROMPT.format(details=self.catalog.details(state["tables"])),
            },
            {"role": "user", "content": state["question"]},
        ]
        if state.get("error"):
            messages += [
                {"role": "assistant", "content": json.dumps({"sql": state.get("sql")})},
                {
                    "role": "user",
                    "content": f"That query failed: {state['error']}. Return a corrected query.",
                },
            ]
        data, r = self.llm.chat_json(messages, max_tokens=1200, reasoning_effort="medium")
        sql = data.get("sql")
        update: AgentState = {
            "attempts": state.get("attempts", 0) + 1,
            "usage": _usage(state, "sql", r),
            "reason": str(data.get("reason", "")),
        }
        if not sql:
            update["status"] = "unanswerable"
            update["sql"] = None
            update["answer"] = (
                "I cannot answer this from the available data: "
                f"{data.get('reason', 'no matching table')}."
            )
        else:
            update["sql"] = str(sql)
        return update

    def _run_sql(self, state: AgentState) -> AgentState:
        try:
            sql = validate_sql(state["sql"] or "")
            columns, rows = self.execute(sql)
        except UnsafeSqlError as exc:
            return {"error": f"rejected by the SQL guard: {exc}"}
        except Exception as exc:  # database error: fed back to the model
            message = str(exc).split("[SQL Server]")[-1][:300]
            return {"error": f"database error: {message}"}
        return {
            "sql": sql,
            "columns": columns,
            "rows": rows[:MAX_ROWS],
            "truncated": len(rows) > MAX_ROWS,
            "error": None,
        }

    def _answer(self, state: AgentState) -> AgentState:
        feedback = ""
        if state.get("ungrounded"):
            feedback = (
                f"A previous draft used figures not in the result: "
                f"{', '.join(state['ungrounded'])}. Remove or correct them.\n"
            )
        r = self.llm.chat(
            [
                {
                    "role": "user",
                    "content": ANSWER_PROMPT.format(
                        question=state["question"],
                        sql=state["sql"],
                        n=len(state["rows"]),
                        truncated=", truncated" if state.get("truncated") else "",
                        table=_table(state["columns"], state["rows"]),
                        feedback=feedback,
                    ),
                }
            ],
            max_tokens=700,
        )
        return {
            "answer": r.content,
            "usage": _usage(state, "answer", r),
            "revised": bool(state.get("ungrounded")),
        }

    def _check(self, state: AgentState) -> AgentState:
        evidence = [v for row in state["rows"] for v in row]
        missing = ungrounded_figures(state["answer"], evidence, state["question"])
        return {"ungrounded": missing, "status": "answered"}

    # ----------------------------------------------------------------- routing
    def _build(self) -> Any:
        g = StateGraph(AgentState)
        for name, fn in (
            ("guard", self._guard),
            ("select_tables", self._select_tables),
            ("write_sql", self._write_sql),
            ("run_sql", self._run_sql),
            ("answer", self._answer),
            ("check", self._check),
        ):
            g.add_node(name, fn)
        g.add_edge(START, "guard")
        g.add_conditional_edges("guard", lambda s: END if s.get("status") else "select_tables")
        g.add_conditional_edges("select_tables", lambda s: END if s.get("status") else "write_sql")
        g.add_conditional_edges("write_sql", lambda s: END if s.get("status") else "run_sql")
        g.add_conditional_edges(
            "run_sql",
            lambda s: (
                "answer"
                if not s.get("error")
                else ("write_sql" if s.get("attempts", 0) < MAX_SQL_ATTEMPTS else END)
            ),
        )
        g.add_edge("answer", "check")
        g.add_conditional_edges(
            "check", lambda s: "answer" if s.get("ungrounded") and not s.get("revised") else END
        )
        return g.compile()

    # ------------------------------------------------------------------ public
    @traced(
        "agent.sql_analyst",
        lambda a: {
            "liquidity.status": a.status,
            "liquidity.grounded": a.grounded,
            "liquidity.attempts": a.attempts,
            "gen_ai.usage.input_tokens": a.prompt_tokens,
            "gen_ai.usage.output_tokens": a.completion_tokens,
        },
    )
    def ask(self, question: str) -> AnalystAnswer:
        started = time.monotonic()
        question = question.strip()[:1000]
        try:
            state: AgentState = self.graph.invoke(
                {"question": question, "attempts": 0, "usage": []}
            )
        except LlmError as exc:
            return AnalystAnswer(
                question,
                "failed",
                "The language model is unavailable.",
                error=str(exc),
                latency_ms=int((time.monotonic() - started) * 1000),
            )
        status = state.get("status") or ("failed" if state.get("error") else "answered")
        usage = state.get("usage", [])
        return AnalystAnswer(
            question=question,
            status=status,
            answer=state.get("answer") or "I could not build a working query for this question.",
            sql=state.get("sql"),
            tables=state.get("tables", []),
            columns=state.get("columns", []),
            rows=state.get("rows", []),
            ungrounded=state.get("ungrounded", []),
            attempts=state.get("attempts", 0),
            prompt_tokens=sum(u["prompt"] for u in usage),
            completion_tokens=sum(u["completion"] for u in usage),
            latency_ms=int((time.monotonic() - started) * 1000),
            error=state.get("error"),
        )
