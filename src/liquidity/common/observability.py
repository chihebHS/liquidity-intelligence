"""Logging and tracing for every job and agent.

- **Logs**: one JSON object per line when ``LIQ_LOG_FORMAT=json`` (what Azure Container
  Apps and Functions ship to Log Analytics), readable text otherwise.
- **Traces**: OpenTelemetry spans around ingestion runs, dbt builds, forecasts, agent
  steps and every LLM call (GenAI semantic conventions: model, input and output tokens).
  Exported to Application Insights when ``APPLICATIONINSIGHTS_CONNECTION_STRING`` is set,
  to the console with ``LIQ_OTEL_CONSOLE=1``, nowhere otherwise (spans are then no-ops,
  so instrumentation costs nothing locally).
"""

from __future__ import annotations

import functools
import json
import logging
import os
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any, ParamSpec, TypeVar

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter
from opentelemetry.trace import Status, StatusCode

SERVICE = "liquidity-intelligence"
P = ParamSpec("P")
R = TypeVar("R")
_configured = False


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        span = trace.get_current_span().get_span_context()
        if span.is_valid:
            payload["trace_id"] = format(span.trace_id, "032x")
            payload["span_id"] = format(span.span_id, "016x")
        for key, value in getattr(record, "fields", {}).items():
            payload[key] = value
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str, ensure_ascii=False)


def setup(component: str = "cli") -> None:
    """Configure logging and tracing once per process."""
    global _configured
    if _configured:
        return
    _configured = True

    handler = logging.StreamHandler(sys.stderr)
    if os.environ.get("LIQ_LOG_FORMAT") == "json":
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    root = logging.getLogger("liquidity")
    root.setLevel(os.environ.get("LIQ_LOG_LEVEL", "INFO"))
    root.addHandler(handler)
    root.propagate = False

    resource = Resource.create(
        {
            "service.name": SERVICE,
            "service.namespace": "liquidity",
            "liquidity.component": component,
        }
    )
    provider = TracerProvider(resource=resource)
    connection = os.environ.get("APPLICATIONINSIGHTS_CONNECTION_STRING")
    if connection:
        from azure.monitor.opentelemetry.exporter import AzureMonitorTraceExporter

        provider.add_span_processor(
            BatchSpanProcessor(AzureMonitorTraceExporter(connection_string=connection))
        )
    elif os.environ.get("LIQ_OTEL_CONSOLE") == "1":
        provider.add_span_processor(BatchSpanProcessor(ConsoleSpanExporter()))
    trace.set_tracer_provider(provider)


def log(logger: logging.Logger, message: str, **fields: Any) -> None:
    """Structured log line: ``fields`` become JSON keys (or a suffix in text mode)."""
    if os.environ.get("LIQ_LOG_FORMAT") == "json":
        logger.info(message, extra={"fields": fields})
    else:
        suffix = " ".join(f"{k}={v}" for k, v in fields.items())
        logger.info(f"{message} {suffix}".rstrip())


def traced(
    name: str, describe: Callable[[Any], dict[str, Any]] | None = None
) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """Decorator: run the function in a span; ``describe(result)`` adds attributes
    (row counts, status, tokens) once it returns."""

    def wrap(fn: Callable[P, R]) -> Callable[P, R]:
        @functools.wraps(fn)
        def inner(*args: P.args, **kwargs: P.kwargs) -> R:
            with span(name) as current:
                result = fn(*args, **kwargs)
                if describe is not None:
                    for key, value in describe(result).items():
                        if value is not None:
                            current.set_attribute(
                                key, value if isinstance(value, int | float | bool) else str(value)
                            )
                return result

        return inner

    return wrap


@contextmanager
def span(name: str, **attributes: Any) -> Iterator[trace.Span]:
    """Trace a unit of work; exceptions are recorded and re-raised."""
    tracer = trace.get_tracer("liquidity")
    with tracer.start_as_current_span(name) as current:
        for key, value in attributes.items():
            if value is not None:
                current.set_attribute(
                    key, value if isinstance(value, int | float | bool) else str(value)
                )
        try:
            yield current
        except Exception as exc:
            current.record_exception(exc)
            current.set_status(Status(StatusCode.ERROR, type(exc).__name__))
            raise
