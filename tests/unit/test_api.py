"""The interface API reshapes warehouse rows into one payload per page; tested with stub
rows so no database is needed."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from liquidity.api import app as api

POSITION = {
    "month_start": "2026-10-01",
    "period_end": "2026-10-31",
    "cash_eur": 16.8e6,
    "total_liquidity_eur": 21.8e6,
    "rcf_undrawn_eur": 5e6,
    "net_debt_eur": -15e6,
    "liquidity_cover_months": 3.3,
    "dso_days": 70.4,
    "cash_conversion_cycle_days": 76.3,
    "trade_working_capital_eur": 18.5e6,
}


def fake_rows(sql: str) -> list[dict[str, Any]]:
    if "mart_liquidity_monthly" in sql:
        return [POSITION, {**POSITION, "cash_eur": 16.2e6, "dso_days": 67.3}]
    if "v_latest_run" in sql:
        return [{"origin": "2026-10-31", "created_at": "2026-11-30T17:00:00"}]
    if "v_latest_scenarios" in sql:
        return [
            {
                "scenario": s,
                "description": "",
                "ending_cash_eur": 13e6,
                "min_closing_cash_eur": 12e6,
                "min_cash_week": 9,
                "min_liquidity_eur": 17e6,
                "weeks_below_buffer": 0,
                "cash_buffer_eur": 5e6,
            }
            for s in ("key_account_default", "base", "sales_down_15", "late_payers")
        ]
    if "v_latest_cash_weekly" in sql:
        return [
            {
                "scenario": s,
                "week": w,
                "week_start": f"2026-11-0{w}",
                "week_end": f"2026-11-0{w}",
                "closing_cash_eur": 1e6 * w,
                "liquidity_eur": 2e6 * w,
                "net_flow_eur": 1e5,
            }
            for s in ("base", "late_payers")
            for w in (1, 2)
        ]
    if "v_latest_cash_components" in sql:
        return [
            {
                "scenario": "base",
                "week": 1,
                "category": "payroll",
                "component": "recurring",
                "amount_eur": -1.2e6,
            }
        ]
    if "v_latest_backtest" in sql:
        return [
            {
                "model": "seasonal",
                "receipts_wape": 0.1,
                "cash_ape_w13": 0.11,
                "bias_w13_eur": 5.8e5,
                "origins": 12,
            }
        ]
    raise AssertionError(sql)


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setattr(api, "_rows", fake_rows)
    return TestClient(api.app)


def test_treasury_payload_shape(client: TestClient) -> None:
    data = client.get("/api/treasury").json()
    assert data["position"]["cash_eur"] == 16.8e6
    assert data["position"]["previous"]["cash_eur"] == 16.2e6
    forecast = data["forecast"]
    assert [s["scenario"] for s in forecast["scenarios"]] == [
        "base",
        "late_payers",
        "sales_down_15",
        "key_account_default",
    ]
    assert forecast["weeks"][0]["closing"] == {"base": 1e6, "late_payers": 1e6}
    assert forecast["components"]["base"]["1"][0]["category"] == "payroll"
    assert forecast["cash_buffer_eur"] == 5e6
    assert data["reliability"][0]["model"] == "seasonal"


def test_missing_data_is_a_clear_404(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(api, "_rows", lambda sql: [])
    res = TestClient(api.app).get("/api/treasury")
    assert res.status_code == 404
    assert "pipeline" in res.json()["detail"]


def test_health_reports_unavailable_warehouse(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(sql: str) -> list[dict[str, Any]]:
        raise ConnectionError("down")

    monkeypatch.setattr(api, "_rows", boom)
    res = TestClient(api.app).get("/api/health")
    assert res.status_code == 503


def test_working_capital_and_risk(monkeypatch: pytest.MonkeyPatch) -> None:
    def rows(sql: str) -> list[dict[str, Any]]:
        if "mart_working_capital_monthly" in sql:
            return [{"month_start": "2026-10-01", "dso_days": 70.4}]
        if "mart_income_statement_monthly" in sql:
            return [{"month_start": "2026-10-01", "revenue_eur": 8e6}]
        if "mart_ar_aging" in sql:
            return [{"not_due": 1.0, "d01_30": 2.0, "d31_60": 3.0, "d61_90": 4.0, "d90_plus": 5.0}]
        if "mart_customer_risk" in sql:
            return [{"customer_id": "C1", "risk_level": "high"}]
        raise AssertionError(sql)

    monkeypatch.setattr(api, "_rows", rows)
    client = TestClient(api.app)
    wc = client.get("/api/working-capital").json()
    assert wc["months"][0]["dso_days"] == 70.4 and wc["income"][0]["revenue_eur"] == 8e6
    risk = client.get("/api/risk").json()
    assert risk["aging"]["d90_plus"] == 5.0 and risk["customers"][0]["customer_id"] == "C1"


def test_note_is_null_before_the_first_brief(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(api, "_rows", lambda sql: [])
    assert TestClient(api.app).get("/api/note").json() == {"note": None}


def test_operations_parses_evaluation_metrics(monkeypatch: pytest.MonkeyPatch) -> None:
    def audit(sql: str) -> list[dict[str, Any]]:
        if "eval_runs" in sql:
            return [{"mode": "replay", "passed": True, "metrics": '{"metrics": {"items": 26}}'}]
        return []

    monkeypatch.setattr(api, "_audit_rows", audit)
    data = TestClient(api.app).get("/api/operations").json()
    assert data["evaluations"][0]["metrics"] == {"items": 26}
    assert data["ingestion_runs"] == [] and data["agent_runs"] == []


def test_analyst_rejects_bad_questions_and_reports_a_missing_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = TestClient(api.app)
    assert client.post("/api/analyst", json={"question": "x"}).status_code == 422
    assert client.post("/api/analyst", json={"question": "a" * 501}).status_code == 422

    class NoKey:
        class llm:
            enabled = False

    monkeypatch.setattr(api, "get_settings", lambda: NoKey())
    assert client.get("/api/analyst").json() == {"enabled": False}
    assert client.post("/api/analyst", json={"question": "Quel est le DSO ?"}).status_code == 503
