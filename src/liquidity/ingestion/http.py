"""HTTP client for external APIs: timeouts, retries with exponential backoff and jitter,
``Retry-After`` support. API keys travel as query parameters (as these APIs require) and
are never logged or stored: landed payloads are response bodies only."""

from __future__ import annotations

import logging
import re
import ssl
from typing import Any

import httpx
import truststore
from tenacity import (
    RetryCallState,
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_random_exponential,
)

log = logging.getLogger(__name__)
USER_AGENT = "liquidity-intelligence/0.1 (+https://github.com)"
RETRYABLE_STATUS = {429, 500, 502, 503, 504}


_SECRET_PARAM = re.compile(r"((?:api_?key|token)=)[^&\s'\"]+", re.IGNORECASE)


def redact(text: str) -> str:
    """Remove credentials from URLs before a message can be logged or stored."""
    return _SECRET_PARAM.sub(lambda m: m.group(1) + "***", text)


class ApiError(Exception):
    """An API call failed after retries. The message never contains credentials."""


class RateLimitedError(Exception):
    """The provider refused the call because a quota is exhausted (not retryable today)."""


def _retryable(exc: BaseException) -> bool:
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code in RETRYABLE_STATUS
    return isinstance(exc, httpx.TransportError)


def _wait(state: RetryCallState) -> float:
    exc = state.outcome.exception() if state.outcome else None
    if isinstance(exc, httpx.HTTPStatusError):
        after = exc.response.headers.get("Retry-After", "")
        if after.isdigit():
            return min(float(after), 60.0)
    return float(wait_random_exponential(multiplier=1, max=30)(state))


class HttpClient:
    def __init__(self, transport: httpx.BaseTransport | None = None, attempts: int = 4) -> None:
        self._client = httpx.Client(
            timeout=httpx.Timeout(30.0, connect=10.0),
            headers={"User-Agent": USER_AGENT},
            transport=transport,
            follow_redirects=True,
            # Use the operating system's trust store: works behind corporate proxies and
            # antivirus TLS inspection, like the browser does.
            verify=truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT),
        )
        self._attempts = attempts

    def get(self, url: str, params: dict[str, Any] | None = None) -> httpx.Response:
        @retry(
            retry=retry_if_exception(_retryable),
            wait=_wait,
            stop=stop_after_attempt(self._attempts),
            reraise=True,
        )
        def _call() -> httpx.Response:
            response = self._client.get(url, params=params)
            response.raise_for_status()
            return response

        try:
            return _call()
        except httpx.HTTPError as exc:
            raise ApiError(redact(f"{type(exc).__name__}: {exc}")) from None

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> HttpClient:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()
