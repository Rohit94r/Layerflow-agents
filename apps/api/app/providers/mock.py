"""Mock provider (MODEL_PROVIDER=mock): deterministic, extractive, schema-valid outputs for every agent task.
For tests and for UI work on machines without a model. The dashboard labels it 'Mock provider' so nobody
mistakes its output for model writing. Per-task outputs live in app/providers/mock_platform.py."""

from __future__ import annotations

import hashlib
import json
import math
import re
from typing import Any

from app.providers.base import ModelResult, ProviderHealth
from app.services.text import numbers_in, sentences, truncate_words, word_count

CONTRAST = re.compile(r"\b(however|but|although|critics|risk|risks|concern|warned|uncertain|despite|challenge)\b", re.I)


def fact_sentences(sources: list[dict[str, Any]], limit: int = 16) -> list[tuple[str, int]]:
    """Sentences worth citing, numbers first; each tagged with its 1-based source index."""
    scored: list[tuple[float, str, int]] = []
    seen: set[str] = set()
    for s in sources:
        idx = int(s.get("index", 1))
        for sent in sentences(s.get("text") or s.get("excerpt") or "")[:40]:
            wc = word_count(sent)
            if wc < 8 or wc > 45:
                continue
            key = sent.lower()[:80]
            if key in seen:
                continue
            seen.add(key)
            score = 2.0 if numbers_in(sent) else 0.0
            score += 0.5 if re.search(r"\b[A-Z][a-z]+ [A-Z][a-z]+", sent) else 0.0
            score -= 0.01 * len(scored)
            scored.append((score, sent.strip(), idx))
    scored.sort(key=lambda x: -x[0])
    return [(s, i) for _, s, i in scored[:limit]]


def research_pack(sources: list[dict[str, Any]], *, title: str) -> dict[str, Any]:
    """Evidence pack for the researcher agent's `synthesize` task: verbatim sentences, so every number is grounded."""
    facts = fact_sentences(sources, limit=12)
    numbers = []
    for sent, idx in facts:
        for n in sorted(numbers_in(sent))[:2]:
            numbers.append({"value": n, "unit": "", "context": truncate_words(sent, 190), "source_index": idx})
    first = sources[0] if sources else {}
    summary = " ".join(sentences(first.get("text") or first.get("excerpt") or "")[:2]) or title
    counter = [s for s, _ in fact_sentences(sources, limit=40) if CONTRAST.search(s)][:3]
    return {
        "summary": truncate_words(summary, 600) if word_count(summary) >= 8 else f"{title}. Coverage from {len(sources)} sources.",
        "key_facts": [{"claim": truncate_words(s, 390), "source_index": i, "confidence": "high"} for s, i in facts] or [
            {"claim": truncate_words(title, 390), "source_index": 1, "confidence": "low"}
        ],
        "numbers": numbers[:12],
        "context": truncate_words(" ".join(s for s, _ in facts[3:6]), 900),
        "counterpoints": [truncate_words(c, 300) for c in counter],
        "open_questions": ["What would change the outcome?", "Which assumption is weakest?"],
    }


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

    def _dispatch(self, task: str, c: dict[str, Any], prompt: str) -> dict[str, Any]:
        if task == "synthesize":
            sources = [{"index": s["index"], "text": s.get("text", "")} for s in c.get("sources", [])]
            return research_pack(sources, title=c.get("topic", ""))
        if task == "smoke":
            return {"ok": True, "reply": "pong"}
        from app.providers.mock_platform import PLATFORM_TASKS

        if task in PLATFORM_TASKS:
            return PLATFORM_TASKS[task](c)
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
        return ProviderHealth(ok=True, provider=self.name, base_url=self.base_url, models=["mock-writer", "mock-fast", "mock-embed"],
                              detail="Mock provider — deterministic extractive output, not a language model", latency_ms=0)
