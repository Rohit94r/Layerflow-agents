"""Mock provider (MODEL_PROVIDER=mock): deterministic, extractive, schema-valid outputs for every agent task.
For tests and for UI work on machines without a model. The dashboard labels it 'Mock provider' so nobody
mistakes its output for model writing."""

from __future__ import annotations

import hashlib
import json
import math
import re
from typing import Any

from aentazo.providers.base import ModelResult, ProviderHealth


class MockProvider:
    name = "mock"
    base_url = "mock://local"

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def generate(
        self,
        *,
        model: str,
        system: str,
        prompt: str,
        schema: dict[str, Any] | None,
        temperature: float,
        max_tokens: int,
        timeout_s: int,
        num_ctx: int | None = None,
        task: str | None = None,
        context: dict[str, Any] | None = None,
        images: list[bytes] | None = None,  # vision input; ignored by this provider
    ) -> ModelResult:
        ctx = context or {}
        self.calls.append({"task": task, "model": model})
        out = self._dispatch(task or "", ctx, prompt)
        text = json.dumps(out)
        return ModelResult(text=text, model=model, provider=self.name, prompt_tokens=len(prompt) // 4, completion_tokens=len(text) // 4, latency_ms=5)

    # ---- tasks ----
    def _dispatch(self, task: str, c: dict[str, Any], prompt: str) -> dict[str, Any]:
        if task == "smoke":
            return {"ok": True, "reply": "pong"}
        from aentazo.providers.mock_platform import PLATFORM_TASKS

        if task in PLATFORM_TASKS:
            return PLATFORM_TASKS[task](c)
        from aentazo.providers.mock_tasks import harness_tasks

        tasks = harness_tasks()
        if task in tasks:
            return tasks[task](c)
        return {}

    async def embed(self, *, model: str, texts: list[str]) -> list[list[float]]:
        out = []
        for t in texts:
            vec = [0.0] * 64
            for tok in re.findall(r"[a-z0-9]+", t.lower()):
                h = int(hashlib.md5(tok.encode()).hexdigest(), 16)
                vec[h % 64] += 1.0
            norm = math.sqrt(sum(x * x for x in vec)) or 1.0
            out.append([x / norm for x in vec])
        return out

    async def health(self) -> ProviderHealth:
        return ProviderHealth(ok=True, provider=self.name, base_url=self.base_url, models=["mock-writer", "mock-fast", "mock-embed"], detail="Mock provider — deterministic extractive output, not a language model", latency_ms=0)
