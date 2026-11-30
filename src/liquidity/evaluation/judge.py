"""LLM-as-judge from another model family (Qwen) than the agents (gpt-oss), to limit
self-preference bias. The judge only sees the evidence the agent had, and scores claims
the deterministic checks cannot: misattributed figures (right number, wrong entity or
period), unsupported causal claims, relevance, and for the treasury note completeness
and actionability. Scores are 1 (bad) to 5 (excellent)."""

from __future__ import annotations

import json
from typing import Any

from liquidity.agents.llm import LlmClient, LlmError

ANSWER_RUBRIC = """You are a meticulous financial controller auditing an analyst's answer.
The EVIDENCE (a SQL query result) is the only source of truth.

Score each criterion from 1 to 5:
- faithfulness: every factual claim and number is supported by the evidence (rounding is \
fine; 1 = invented facts).
- attribution: every number is attributed to the right entity, period, scenario and unit \
(1 = numbers swapped or mislabelled).
- relevance: the answer addresses the question that was asked.

Return only JSON: {{"faithfulness": n, "attribution": n, "relevance": n, \
"issues": ["<short issue>", ...]}}

QUESTION: {question}
EVIDENCE (columns then rows):
{evidence}
ANSWER:
{answer}"""

NOTE_RUBRIC = """You are the CFO's chief of staff auditing a weekly treasury note.
The FACTS JSON is the only source of truth.

Score each criterion from 1 to 5:
- faithfulness: every claim and number is supported by the facts (1 = invented).
- attribution: numbers are attributed to the right model, scenario, customer, period and \
unit (e.g. a customer's overdue share is not a share of total receivables).
- completeness: covers liquidity, the 13-week forecast and scenarios, risks, macro \
context and news, recommendations, and forecast reliability.
- actionability: recommendations are concrete and tied to figures from the facts.

Return only JSON: {{"faithfulness": n, "attribution": n, "completeness": n, \
"actionability": n, "issues": ["<short issue>", ...]}}

FACTS:
{facts}
NOTE:
{note}"""


def _scores(data: dict[str, Any], keys: tuple[str, ...]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k in keys:
        try:
            out[k] = max(1, min(5, int(data[k])))
        except (KeyError, TypeError, ValueError):
            out[k] = None
    issues = data.get("issues") or []
    out["issues"] = [str(i)[:200] for i in issues][:5] if isinstance(issues, list) else []
    return out


def _evidence(columns: list[str], rows: list[tuple[Any, ...]], limit: int = 40) -> str:
    lines = [" | ".join(columns)] + [
        " | ".join("" if v is None else str(v) for v in r) for r in rows[:limit]
    ]
    return "\n".join(lines)


def judge_answer(
    llm: LlmClient,
    model: str,
    question: str,
    columns: list[str],
    rows: list[tuple[Any, ...]],
    answer: str,
) -> dict[str, Any]:
    prompt = ANSWER_RUBRIC.format(
        question=question, evidence=_evidence(columns, rows), answer=answer
    )
    try:
        data, _ = llm.chat_json([{"role": "user", "content": prompt}], model=model, max_tokens=1200)
    except LlmError as exc:
        return {"error": str(exc)[:200]}
    return _scores(data, ("faithfulness", "attribution", "relevance"))


def judge_note(llm: LlmClient, model: str, facts: dict[str, Any], note: str) -> dict[str, Any]:
    prompt = NOTE_RUBRIC.format(
        facts=json.dumps(facts, ensure_ascii=False, separators=(",", ":")), note=note
    )
    try:
        data, _ = llm.chat_json([{"role": "user", "content": prompt}], model=model, max_tokens=1500)
    except LlmError as exc:
        return {"error": str(exc)[:200]}
    return _scores(data, ("faithfulness", "attribution", "completeness", "actionability"))
