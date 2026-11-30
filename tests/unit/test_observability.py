"""Spans carry the attributes operators need (tokens, status), and JSON logs are
machine-readable with the trace id for correlation."""

from __future__ import annotations

import json
import logging

import pytest
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from liquidity.agents.catalog import Catalog, TableDoc
from liquidity.agents.sql_agent import SqlAnalyst
from liquidity.common.config import LlmSettings, Settings
from liquidity.common.observability import JsonFormatter, span
from tests.unit.agents_support import ScriptedApi

_EXPORTER = InMemorySpanExporter()
_PROVIDER = TracerProvider()
_PROVIDER.add_span_processor(SimpleSpanProcessor(_EXPORTER))
trace.set_tracer_provider(_PROVIDER)


@pytest.fixture(autouse=True)
def _clear() -> None:
    _EXPORTER.clear()


def test_agent_and_llm_calls_are_traced_with_tokens() -> None:
    llm = LlmSettings()
    wc = "marts.mart_working_capital_monthly"
    catalog = Catalog(
        {
            wc: TableDoc(
                "marts", "mart_working_capital_monthly", "KPIs", [("dso_days", "decimal", "")]
            )
        }
    )
    api = (
        ScriptedApi()
        .add(llm.fast_model, {"tables": [wc]})
        .add(
            llm.model,
            {"sql": "SELECT TOP 1 dso_days FROM marts.mart_working_capital_monthly"},
            "DSO: 70.4 days.",
        )
    )
    agent = SqlAnalyst(
        Settings(), api.client(), catalog, executor=lambda sql: (["dso_days"], [(70.36,)])
    )
    agent.ask("What is the DSO?")

    spans = {s.name: s for s in _EXPORTER.get_finished_spans()}
    root = spans["agent.sql_analyst"]
    assert root.attributes["liquidity.status"] == "answered"
    assert root.attributes["gen_ai.usage.input_tokens"] > 0
    llm_spans = [s for s in _EXPORTER.get_finished_spans() if s.name == "llm.chat"]
    assert len(llm_spans) == 4  # guard, table selection, SQL, answer
    assert all(s.parent and s.context.trace_id == root.context.trace_id for s in llm_spans)
    assert {s.attributes["gen_ai.request.model"] for s in llm_spans} >= {llm.model, llm.fast_model}


def test_failures_are_recorded_on_the_span() -> None:
    with pytest.raises(ValueError), span("job"):
        raise ValueError("boom")
    (job,) = _EXPORTER.get_finished_spans()
    assert job.status.status_code.name == "ERROR"
    assert job.events[0].name == "exception"


def test_json_logs_include_fields_and_trace_id() -> None:
    record = logging.LogRecord("liquidity.test", logging.INFO, __file__, 1, "loaded", None, None)
    record.fields = {"rows": 42}
    with span("job"):
        line = json.loads(JsonFormatter().format(record))
    assert line["message"] == "loaded" and line["rows"] == 42
    assert len(line["trace_id"]) == 32
