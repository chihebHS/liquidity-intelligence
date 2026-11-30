"""Markdown rendering of an evaluation run (committed under docs/evaluation)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from liquidity.evaluation.runner import EvalReport


def _fmt(v: Any) -> str:
    if v is None:
        return "-"
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, float):
        return f"{v:.3f}" if v < 10 else f"{v:,.0f}"
    return str(v)


def _mark(ok: bool | None) -> str:
    return "-" if ok is None else ("✅" if ok else "❌")


def render_markdown(report: EvalReport) -> str:
    m = report.metrics
    lines = [
        "# Evaluation report",
        "",
        f"- Run `{report.run_id}`, {report.created_at}, LLM mode `{report.mode}`",
        f"- Gate: **{'PASSED' if report.passed else 'FAILED'}**"
        if report.gate
        else "- Gate: not applied (partial run)",
        f"- Golden questions: {m['items']}, passed {m['passed']}",
        "",
        "## Gate",
        "",
        "| Check | Value | Bar | |",
        "|---|---|---|---|",
    ]
    for name, g in report.gate.items():
        lines.append(f"| {name} | {_fmt(g['value'])} | {g['bar']} | {_mark(g['passed'])} |")
    lines += [
        "",
        "## SQL analyst",
        "",
        "| Metric | Value |",
        "|---|---|",
    ]
    for key in (
        "answer_items_pass_rate",
        "execution_accuracy",
        "answer_accuracy",
        "grounded_rate",
        "decline_pass_rate",
        "refuse_pass_rate",
        "judge_faithfulness_avg",
        "judge_attribution_avg",
        "judge_relevance_avg",
        "avg_tokens",
        "avg_latency_s",
    ):
        lines.append(f"| {key} | {_fmt(m.get(key))} |")
    lines += [
        "",
        "Pass rate by category: "
        + ", ".join(f"{k} {_fmt(v)}" for k, v in m["pass_rate_by_category"].items()),
        "",
    ]
    lines += [
        "| Item | Expect | Status | Result | Answer | Grounded | Judge F/A/R | Tokens | s |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for s in report.items:
        j = s.judge or {}
        judge = "/".join(_fmt(j.get(k)) for k in ("faithfulness", "attribution", "relevance"))
        lines.append(
            f"| {s.item.id} | {s.item.expect} | {s.status} | {_mark(s.execution_ok)} | "
            f"{_mark(s.answer_ok)} | {_mark(s.grounded)} | {judge if s.judge else '-'} | "
            f"{s.tokens} | {s.latency_ms / 1000:.1f} |"
        )
    failures = [
        s
        for s in report.items
        if not s.passed
        or (
            s.judge
            and min(
                (v for v in (s.judge.get("faithfulness"), s.judge.get("attribution")) if v),
                default=5,
            )
            < 4
        )
    ]
    if failures:
        lines += ["", "### Findings", ""]
        for s in failures:
            lines.append(
                f"**{s.item.id}** ({'failed' if not s.passed else 'judge flag'}): {s.item.question}"
            )
            if s.missing_in_result:
                lines.append(f"- values missing from the query result: {s.missing_in_result}")
            if s.missing_in_answer:
                lines.append(f"- values missing from the answer: {s.missing_in_answer}")
            for n in s.notes:
                lines.append(f"- {n}")
            if s.judge and s.judge.get("issues"):
                lines.append(f"- judge: {'; '.join(s.judge['issues'])}")
            if s.sql:
                lines.append(f"- SQL: `{s.sql}`")
            lines.append(f"- answer: {s.answer.strip()[:400]!r}")
            lines.append("")
    note = report.note
    if note:
        j = note.get("judge") or {}
        lines += [
            "",
            "## Treasury note (forecaster)",
            "",
            f"- status {note.get('status')}, sections complete "
            f"{_fmt(note.get('sections_complete'))}, grounded {_fmt(note.get('grounded'))}, "
            f"revised {_fmt(note.get('revised'))}, {note.get('tokens')} tokens",
            "- judge: "
            + ", ".join(
                f"{k} {_fmt(j.get(k))}"
                for k in ("faithfulness", "attribution", "completeness", "actionability")
            ),
        ]
        if j.get("issues"):
            lines.append("- judge issues: " + "; ".join(j["issues"]))
        lines.append("- sample: [treasury_note_sample.md](treasury_note_sample.md)")
    f = report.forecast
    lines += [
        "",
        "## Forecast (rolling backtest, seasonal model)",
        "",
        f"- receipts WAPE {_fmt(f.get('receipts_wape'))}, payments WAPE "
        f"{_fmt(f.get('payments_wape'))}, week-13 cash error {_fmt(f.get('cash_ape_w13'))} "
        f"over {f.get('origins')} origins",
        "",
    ]
    return "\n".join(lines)
