"""Scripted LLM for offline agent tests: an httpx transport that answers like the Groq API,
returning prepared responses per model, in order."""

from __future__ import annotations

import json
from collections import defaultdict, deque
from typing import Any

import httpx
from pydantic import SecretStr

from liquidity.agents.llm import LlmClient
from liquidity.common.config import LlmSettings


class ScriptedApi:
    def __init__(self, guard_score: float = 0.001) -> None:
        self.guard_score = guard_score
        self.queues: dict[str, deque[str]] = defaultdict(deque)
        self.requests: list[dict[str, Any]] = []

    def add(self, model: str, *contents: str | dict[str, Any]) -> ScriptedApi:
        for c in contents:
            self.queues[model].append(c if isinstance(c, str) else json.dumps(c))
        return self

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.requests.append(body)
        model = body["model"]
        if "prompt-guard" in model:
            content = str(self.guard_score)
        elif self.queues[model]:
            content = self.queues[model].popleft()
        else:
            return httpx.Response(500, text=f"no scripted response left for {model}")
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"role": "assistant", "content": content}}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 20},
            },
        )

    def client(self, settings: LlmSettings | None = None) -> LlmClient:
        settings = settings or LlmSettings(api_key=SecretStr("test-key"))
        return LlmClient(settings, mode="live", transport=httpx.MockTransport(self.handler))
