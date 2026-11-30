"""SQL guard, grounding check and LLM client behaviour (offline)."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
from pydantic import SecretStr

from liquidity.agents.grounding import extract_figures, ungrounded_figures
from liquidity.agents.llm import CassetteMissingError, LlmClient, LlmError
from liquidity.agents.sqlguard import UnsafeSqlError, validate_sql
from liquidity.common.config import LlmSettings

SAFE = [
    "SELECT TOP 5 customer_id FROM marts.mart_customer_risk ORDER BY open_amount_eur DESC",
    "WITH x AS (SELECT customer_id FROM marts.dim_customer) SELECT COUNT(*) FROM x",
    "SELECT week, closing_cash_eur FROM forecast.v_latest_cash_weekly WHERE scenario = 'base'",
    "SELECT a.month_start FROM marts.mart_balance_sheet_monthly a JOIN "
    "marts.mart_cash_flow_monthly b ON a.month_start = b.month_start",
]
UNSAFE = {
    "SELECT * FROM raw.erp_customers": "outside the allowed schemas",
    "SELECT * FROM marts.dim_customer; DROP TABLE marts.dim_customer": "one statement",
    "DELETE FROM marts.dim_customer": "only SELECT",
    "UPDATE marts.dim_customer SET segment = 'x'": "only SELECT",
    "SELECT * INTO marts.copy FROM marts.dim_customer": "INTO",
    "SELECT * FROM sys.tables": "outside the allowed schemas",
    "SELECT * FROM OPENROWSET('SQLNCLI', 'x', 'select 1')": "not allowed",
    "EXEC xp_cmdshell 'dir'": "only SELECT",
    "SELECT * FROM otherdb.marts.dim_customer": "cross-database",
    "SELECT name FROM dim_customer": "outside the allowed schemas",
    "SELECT 1": "at least one table",
    "SELECT a FROM marts.dim_customer UNION SELECT b FROM staging.stg_erp__customers": (
        "outside the allowed schemas"
    ),
    "this is not sql": "",
}


@pytest.mark.parametrize("sql", SAFE)
def test_safe_queries_pass(sql: str) -> None:
    assert validate_sql(sql)


@pytest.mark.parametrize(("sql", "reason"), UNSAFE.items())
def test_unsafe_queries_are_rejected(sql: str, reason: str) -> None:
    with pytest.raises(UnsafeSqlError, match=reason or None):
        validate_sql(sql)


# ------------------------------------------------------------------ grounding
EVIDENCE = [
    Decimal("12873412.55"),
    Decimal("0.3912"),
    70.37,
    "C00001",
    Decimal("2235131.63"),
    514546.27,
    3.3096,
]


@pytest.mark.parametrize(
    "answer",
    [
        "La trésorerie descend à 12,9 M€ en semaine 9.",
        "Low point 12.87 M EUR, 39 % overdue, DSO 70.4 days.",
        "C00001 doit 2 235 131,63 EUR, soit 2,2 M€.",
        "Biais de +514 k€, couverture de 3,3 mois.",
        "Le DSO est de 70 jours en octobre 2026.",
    ],
)
def test_grounded_answers(answer: str) -> None:
    assert ungrounded_figures(answer, EVIDENCE) == []


@pytest.mark.parametrize(
    ("answer", "bad"),
    [
        ("Cash ends at 14.2 M€.", "14.2 M€"),
        ("45% of the exposure is overdue.", "45%"),
        ("The error is 0,1142.", "0,1142"),
    ],
)
def test_invented_figures_are_flagged(answer: str, bad: str) -> None:
    assert ungrounded_figures(answer, [Decimal("12873412.55"), 0.3912, 0.114333]) == [bad]


def test_figure_parsing() -> None:
    parsed = {
        f.text: f.values
        for f in extract_figures("−3,9 M€ ; 2 235 131,63 € ; 3,3 mois ; 70,368 jours")
    }
    assert parsed["−3,9 M€"] == (-3_900_000.0,)
    assert parsed["2 235 131,63"] == (2_235_131.63,)
    assert parsed["3,3"] == (3.3,)  # "mois" is not "M"
    assert parsed["70,368"] == (70368.0, 70.368)  # ambiguous separator: both readings


# ------------------------------------------------------------------ LLM client
def _settings() -> LlmSettings:
    return LlmSettings(api_key=SecretStr("k"))


def _ok(content: str) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "choices": [{"message": {"content": content}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 2},
        },
    )


def test_record_then_replay(tmp_path: Path) -> None:
    live = LlmClient(
        _settings(),
        mode="record",
        cassette_dir=tmp_path,
        transport=httpx.MockTransport(lambda r: _ok("hello")),
    )
    assert live.chat([{"role": "user", "content": "hi"}]).content == "hello"

    offline = LlmClient(
        _settings(),
        mode="replay",
        cassette_dir=tmp_path,
        transport=httpx.MockTransport(lambda r: httpx.Response(500)),
    )
    replayed = offline.chat([{"role": "user", "content": "hi"}])
    assert replayed.content == "hello" and replayed.from_cassette
    with pytest.raises(CassetteMissingError):
        offline.chat([{"role": "user", "content": "a different prompt"}])


def test_rate_limit_is_retried() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, headers={"retry-after": "0"})
        return _ok("done")

    client = LlmClient(_settings(), transport=httpx.MockTransport(handler))
    assert client.chat([{"role": "user", "content": "x"}]).content == "done"
    assert calls["n"] == 2


def test_json_fences_are_accepted_and_garbage_rejected() -> None:
    fenced = LlmClient(
        _settings(), transport=httpx.MockTransport(lambda r: _ok('```json\n{"a": 1}\n```'))
    )
    assert fenced.chat_json([{"role": "user", "content": "x"}])[0] == {"a": 1}
    garbage = LlmClient(_settings(), transport=httpx.MockTransport(lambda r: _ok("nope")))
    with pytest.raises(LlmError):
        garbage.chat_json([{"role": "user", "content": "x"}])


def test_guard_fails_closed_on_unreadable_verdict() -> None:
    client = LlmClient(_settings(), transport=httpx.MockTransport(lambda r: _ok("??")))
    assert client.guard_score("hello") == 1.0


def test_missing_api_key_is_explicit() -> None:
    client = LlmClient(LlmSettings(api_key=None))
    with pytest.raises(LlmError, match="API key"):
        client.chat([{"role": "user", "content": "x"}])


def test_json_validation_failure_falls_back_to_free_text() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(400, json={"error": {"code": "json_validate_failed"}})
        return _ok('{"sql": "SELECT 1"}')

    client = LlmClient(_settings(), transport=httpx.MockTransport(handler))
    assert client.chat_json([{"role": "user", "content": "x"}])[0] == {"sql": "SELECT 1"}


def test_record_mode_reuses_existing_recordings(tmp_path: Path) -> None:
    first = LlmClient(
        _settings(),
        mode="record",
        cassette_dir=tmp_path,
        transport=httpx.MockTransport(lambda r: _ok("first")),
    )
    first.chat([{"role": "user", "content": "hi"}])
    again = LlmClient(
        _settings(),
        mode="record",
        cassette_dir=tmp_path,
        transport=httpx.MockTransport(lambda r: _ok("second")),
    )
    assert again.chat([{"role": "user", "content": "hi"}]).content == "first"


def test_recorded_api_errors_replay_identically(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if json.loads(request.content).get("response_format"):
            return httpx.Response(400, json={"error": {"code": "json_validate_failed"}})
        return _ok('{"ok": true}')

    live = LlmClient(
        _settings(), mode="record", cassette_dir=tmp_path, transport=httpx.MockTransport(handler)
    )
    assert live.chat_json([{"role": "user", "content": "x"}])[0] == {"ok": True}
    offline = LlmClient(
        _settings(),
        mode="replay",
        cassette_dir=tmp_path,
        transport=httpx.MockTransport(lambda r: httpx.Response(500)),
    )
    assert offline.chat_json([{"role": "user", "content": "x"}])[0] == {"ok": True}
