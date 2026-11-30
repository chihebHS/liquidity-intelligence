"""LLM client for any OpenAI-compatible chat API (Groq by default).

Production concerns handled here, once, for every agent:

- **Rate limits**: Groq's free tier allows 8 000 tokens per minute per model. A client-side
  sliding window waits before a call that would exceed it; HTTP 429 responses are retried
  after ``Retry-After``.
- **Cassettes** (``mode``): ``live`` calls the API; ``record`` calls it and stores the
  response; ``replay`` only reads stored responses and fails on a miss. Tests and CI run
  in replay: deterministic, free, offline. A prompt change invalidates its cassette, which
  is exactly what a regression suite needs.
- **Accounting**: every response carries model, tokens and latency for the audit log.
- **Safety**: ``guard_score`` asks a prompt-injection classifier before untrusted text
  reaches an agent.
"""

from __future__ import annotations

import hashlib
import json
import ssl
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import httpx
import truststore

from liquidity.common.config import LlmSettings
from liquidity.common.observability import span

Mode = Literal["live", "record", "replay"]
Message = dict[str, str]
CASSETTE_DIR = Path(__file__).resolve().parents[3] / "tests" / "cassettes"


class LlmError(Exception):
    pass


class CassetteMissingError(LlmError):
    pass


@dataclass(frozen=True)
class LlmResponse:
    content: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    latency_ms: int
    from_cassette: bool = False

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens


class TokenWindow:
    """Sliding one-minute window of tokens used, per model."""

    def __init__(self, tokens_per_minute: int) -> None:
        self.limit = tokens_per_minute
        self.used: dict[str, deque[tuple[float, int]]] = {}

    def wait_for(self, model: str, estimate: int) -> float:
        window = self.used.setdefault(model, deque())
        waited = 0.0
        while True:
            now = time.monotonic()
            while window and now - window[0][0] > 60:
                window.popleft()
            if sum(t for _, t in window) + estimate <= self.limit or not window:
                return waited
            pause = 60 - (now - window[0][0]) + 0.5
            time.sleep(pause)
            waited += pause

    def record(self, model: str, tokens: int) -> None:
        self.used.setdefault(model, deque()).append((time.monotonic(), tokens))


def _estimate_tokens(messages: list[Message], max_tokens: int) -> int:
    chars = sum(len(m["content"]) for m in messages)
    return int(chars / 3.2) + max_tokens // 2


class LlmClient:
    def __init__(
        self,
        settings: LlmSettings,
        *,
        mode: Mode | None = None,
        cassette_dir: Path | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.settings = settings
        self.mode: Mode = mode or settings.mode
        self.cassette_dir = cassette_dir or CASSETTE_DIR
        self.window = TokenWindow(int(settings.tokens_per_minute * 0.9))
        self._http = httpx.Client(
            timeout=httpx.Timeout(90.0, connect=10.0),
            verify=truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT),
            transport=transport,
        )

    # ------------------------------------------------------------------ public
    def chat(
        self,
        messages: list[Message],
        *,
        model: str | None = None,
        max_tokens: int = 1500,
        json_mode: bool = False,
        reasoning_effort: Literal["low", "medium", "high"] = "low",
    ) -> LlmResponse:
        model = model or self.settings.model
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": self.settings.temperature,
            "max_completion_tokens": max_tokens,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        if model.startswith("openai/gpt-oss"):
            payload["reasoning_effort"] = reasoning_effort
            payload["include_reasoning"] = False
        elif model.startswith("qwen/"):
            payload["reasoning_format"] = "hidden"
        return self._cached(payload, lambda: self._call(payload))

    def chat_json(
        self, messages: list[Message], **kwargs: Any
    ) -> tuple[dict[str, Any], LlmResponse]:
        try:
            response = self.chat(messages, json_mode=True, **kwargs)
        except LlmError as exc:
            # Groq rejects a generation that breaks its JSON validator (HTTP 400
            # json_validate_failed). Retry once in free text and parse it ourselves.
            if "json_validate_failed" not in str(exc):
                raise
            response = self.chat(
                [*messages, {"role": "user", "content": "Answer with a single JSON object."}],
                **kwargs,
            )
        try:
            data = json.loads(_strip_fences(response.content))
        except json.JSONDecodeError as exc:
            raise LlmError(f"model did not return JSON: {response.content[:200]!r}") from exc
        if not isinstance(data, dict):
            raise LlmError("model returned JSON that is not an object")
        return data, response

    def guard_score(self, text: str) -> float:
        """Probability (0-1) that ``text`` is a prompt-injection or jailbreak attempt."""
        payload: dict[str, Any] = {
            "model": self.settings.guard_model,
            "messages": [{"role": "user", "content": text[:2000]}],
            "max_completion_tokens": 1,
        }
        response = self._cached(payload, lambda: self._call(payload, guard=True))
        try:
            return float(response.content.strip())
        except ValueError:
            return 1.0  # unreadable verdict: fail closed

    def close(self) -> None:
        self._http.close()

    # ----------------------------------------------------------------- plumbing
    def _key(self, payload: dict[str, Any]) -> str:
        return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()

    def _cached(self, payload: dict[str, Any], call: Any) -> LlmResponse:
        key = self._key(payload)
        path = self.cassette_dir / key[:2] / f"{key}.json"
        if self.mode == "replay" and not path.exists():
            raise CassetteMissingError(
                f"no recorded response for this prompt ({key[:12]}); re-record with "
                "LIQ_LLM__MODE=record"
            )
        if self.mode in ("record", "replay") and path.exists():
            # record only what is new: unchanged prompts keep their recorded response
            data = json.loads(path.read_text(encoding="utf-8"))
            if "error" in data:  # a recorded API error replays as the same error
                raise LlmError(data["error"])
            return LlmResponse(**{**data, "from_cassette": True})
        try:
            response: LlmResponse = call()
        except LlmError as exc:
            if self.mode == "record" and "HTTP 4" in str(exc):  # deterministic rejections
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps({"error": str(exc)}, indent=1), encoding="utf-8")
            raise
        if self.mode == "record":
            path.parent.mkdir(parents=True, exist_ok=True)
            record = {k: v for k, v in response.__dict__.items() if k != "from_cassette"}
            path.write_text(json.dumps(record, indent=1), encoding="utf-8")
        return response

    def _call(self, payload: dict[str, Any], *, guard: bool = False) -> LlmResponse:
        with span(
            "llm.chat", **{"gen_ai.system": "groq", "gen_ai.request.model": payload["model"]}
        ) as current:
            response = self._call_api(payload, guard=guard)
            current.set_attribute("gen_ai.usage.input_tokens", response.prompt_tokens)
            current.set_attribute("gen_ai.usage.output_tokens", response.completion_tokens)
            return response

    def _call_api(self, payload: dict[str, Any], *, guard: bool = False) -> LlmResponse:
        if self.settings.api_key is None:
            raise LlmError("no LLM API key configured (LIQ_LLM__API_KEY)")
        model = payload["model"]
        if not guard:
            self.window.wait_for(
                model, _estimate_tokens(payload["messages"], payload["max_completion_tokens"])
            )
        headers = {"Authorization": f"Bearer {self.settings.api_key.get_secret_value()}"}
        url = f"{self.settings.base_url.rstrip('/')}/chat/completions"
        for attempt in range(6):
            started = time.monotonic()
            try:
                resp = self._http.post(url, json=payload, headers=headers)
            except httpx.TransportError as exc:
                if attempt == 5:
                    raise LlmError(f"network error: {type(exc).__name__}") from None
                time.sleep(2**attempt)
                continue
            if resp.status_code == 429 or resp.status_code >= 500:
                retry_after = resp.headers.get("retry-after", "")
                time.sleep(
                    float(retry_after)
                    if retry_after.replace(".", "").isdigit()
                    else 2 ** (attempt + 1)
                )
                continue
            if resp.status_code >= 400:
                raise LlmError(f"HTTP {resp.status_code}: {resp.text[:300]}")
            body = resp.json()
            usage = body.get("usage") or {}
            content = (body["choices"][0]["message"].get("content") or "").strip()
            result = LlmResponse(
                content=content,
                model=model,
                prompt_tokens=int(usage.get("prompt_tokens", 0)),
                completion_tokens=int(usage.get("completion_tokens", 0)),
                latency_ms=int((time.monotonic() - started) * 1000),
            )
            if not guard:
                self.window.record(model, result.total_tokens)
            return result
        raise LlmError("rate limited: gave up after 6 attempts")


def _strip_fences(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else ""
        text = text.rsplit("```", 1)[0]
    return text.strip()
