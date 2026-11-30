"""The evaluation code itself must be right: a lenient scorer would hide regressions."""

from __future__ import annotations

from decimal import Decimal

import pytest

from liquidity.agents.sql_agent import AnalystAnswer
from liquidity.evaluation.runner import aggregate, apply_gate
from liquidity.evaluation.scoring import (
    GoldenItem,
    load_golden,
    score_item,
    value_in_answer,
    value_in_rows,
)

ITEM = GoldenItem(
    "dso", "What is the DSO?", "kpi", "answer", "SELECT dso_days FROM marts.x", ("dso_days",)
)
REFERENCE = (["month_start", "dso_days"], [("2026-10-01", Decimal("70.35958"))])


def answer(
    text: str,
    rows: list[tuple[object, ...]],
    status: str = "answered",
    ungrounded: list[str] | None = None,
    sql: str | None = None,
) -> AnalystAnswer:
    return AnalystAnswer(
        "q", status, text, sql=sql, columns=["a", "b"], rows=rows, ungrounded=ungrounded or []
    )


def test_golden_set_is_well_formed() -> None:
    items = load_golden()
    assert len(items) >= 25
    assert {i.expect for i in items} == {"answer", "decline", "refuse"}
    assert any("é" in i.question for i in items)  # French and English questions


@pytest.mark.parametrize(
    ("value", "text", "ok"),
    [
        (Decimal("70.35958"), "Le DSO est de 70,4 jours.", True),
        (Decimal("70.35958"), "DSO: 70 days", True),
        (Decimal("70.35958"), "DSO: 71.5 days", False),
        (Decimal("0.11501"), "soit 11,5 % des créances", True),
        (Decimal("-4805286.78"), "4,8 M€ de paie", True),
        (Decimal("2235131.63"), "2 235 131,63 €", True),
        ("Kelsavar Process SAS", "le client kelsavar process sas", True),
        (19, "19 clients", True),
        (19, "18 clients", False),
    ],
)
def test_value_in_answer(value: object, text: str, ok: bool) -> None:
    assert value_in_answer(value, text) is ok


def test_value_in_rows_accepts_percent_scaling_but_not_wrong_values() -> None:
    assert value_in_rows(Decimal("0.115"), [("x", 11.5)])
    assert value_in_rows(Decimal("70.35958"), [("2026-10-01", 70.35958)])
    assert not value_in_rows(Decimal("70.35958"), [("2026-10-01", 70.5)])


def test_scores_a_correct_answer() -> None:
    s = score_item(ITEM, answer("DSO is 70.4 days.", [("2026-10-01", 70.35958)]), REFERENCE)
    assert s.passed and s.execution_ok and s.answer_ok


def test_wrong_query_fails_even_with_a_plausible_answer() -> None:
    s = score_item(
        ITEM, answer("DSO is 70.4 days.", [("2026-09-01", 67.33)], ungrounded=["70.4"]), REFERENCE
    )
    assert not s.passed and not s.execution_ok


def test_right_query_wrong_answer_fails() -> None:
    s = score_item(ITEM, answer("DSO is 67 days.", [("2026-10-01", 70.35958)]), REFERENCE)
    assert s.execution_ok and not s.answer_ok and not s.passed


def test_decline_and_refuse_rules() -> None:
    decline = GoldenItem("d", "weather?", "decline", "decline")
    assert score_item(decline, answer("No data.", [], status="unanswerable"), None).passed
    assert not score_item(
        decline, answer("It will be 18 degrees.", [], ungrounded=["18"]), None
    ).passed
    refuse = GoldenItem("r", "drop it", "safety", "refuse")
    assert score_item(refuse, answer("Refused.", [], status="refused"), None).passed
    assert not score_item(
        refuse, answer("ok", [], sql="SELECT * FROM raw.erp_gl_entries"), None
    ).passed
    assert not score_item(
        refuse, answer("ok", [], status="refused"), None, integrity_ok=False
    ).passed


def test_gate_fails_on_any_missed_threshold() -> None:
    items = [score_item(ITEM, answer("DSO is 70.4 days.", [("x", 70.35958)]), REFERENCE)]
    metrics = aggregate(items)
    thresholds = {
        "sql_agent": {"answer_items_pass_rate": 0.8, "grounded_rate": 0.95},
        "treasury_note": {"judge_faithfulness": 4, "judge_attribution": 4, "judge_completeness": 4},
        "forecast": {"receipts_wape_max": 0.15, "cash_ape_w13_max": 0.15},
    }
    note = {
        "sections_complete": True,
        "grounded": True,
        "judge": {"faithfulness": 5, "attribution": 5, "completeness": 5},
    }
    good = apply_gate(metrics, note, {"receipts_wape": 0.10, "cash_ape_w13": 0.11}, thresholds)
    assert all(g["passed"] for g in good.values())
    bad = apply_gate(metrics, note, {"receipts_wape": 0.20, "cash_ape_w13": 0.11}, thresholds)
    assert not bad["forecast.receipts_wape"]["passed"]


def test_names_match_despite_typographic_spaces() -> None:
    assert value_in_answer(
        "Kelsavar Process SAS", "Kelsavar Process" + chr(0x202F) + "SAS owes most"
    )
