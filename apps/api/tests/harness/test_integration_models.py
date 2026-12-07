"""Optional integration tests against a REAL model endpoint. Excluded from the default offline suite.

    # local Ollama with the models pulled
    INTEGRATION_OLLAMA_URL=http://localhost:11434 python -m pytest -m integration tests/harness/test_integration_models.py
    # any OpenAI-compatible endpoint
    INTEGRATION_OPENAI_URL=https://… INTEGRATION_OPENAI_KEY=… INTEGRATION_OPENAI_MODEL=… python -m pytest -m integration …
"""

from __future__ import annotations

import os

import pytest
from pydantic import BaseModel

pytestmark = pytest.mark.integration


class Reason(BaseModel):
    reason: str
    category: str


SYSTEM = "You explain lead scores. Reply with JSON only."
PROMPT = ('A lead scored 85 (hot) because: budget stated ≥ threshold (+25), timeline within 30 days (+20), city in service '
          'area (+15), course offered (+15), business email (+10). Write one sentence `reason` and repeat the `category`.')


async def _structured_call(provider, model: str) -> Reason:
    from aentazo.core.agent import parse_json

    result = await provider.generate(model=model, system=SYSTEM, prompt=PROMPT + '\nJSON: {"reason": "...", "category": "hot"}',
                                     schema=Reason.model_json_schema(), temperature=0.1, max_tokens=200, timeout_s=300, task="integration")
    return Reason.model_validate(parse_json(result.text))


@pytest.mark.skipif(not os.environ.get("INTEGRATION_OLLAMA_URL"), reason="set INTEGRATION_OLLAMA_URL to a running Ollama")
async def test_real_ollama_fast_model_returns_schema_valid_json():
    from aentazo.core.config import get_settings
    from aentazo.providers.ollama import OllamaProvider

    provider = OllamaProvider(os.environ["INTEGRATION_OLLAMA_URL"])
    health = await provider.health()
    assert health.ok, health.detail
    fast = get_settings().model_fast
    assert any(m.startswith(fast.split(":")[0]) for m in health.models), f"pull {fast} first (ollama pull {fast})"
    out = await _structured_call(provider, fast)
    assert out.reason.strip() and out.category.lower() == "hot"


@pytest.mark.skipif(not os.environ.get("INTEGRATION_OPENAI_URL"), reason="set INTEGRATION_OPENAI_URL (+ _KEY, _MODEL)")
async def test_real_openai_compatible_endpoint_returns_schema_valid_json():
    from aentazo.providers.openai_compat import OpenAICompatProvider

    provider = OpenAICompatProvider(os.environ["INTEGRATION_OPENAI_URL"], os.environ.get("INTEGRATION_OPENAI_KEY", ""))
    out = await _structured_call(provider, os.environ.get("INTEGRATION_OPENAI_MODEL", "gpt-4o-mini"))
    assert out.reason.strip() and out.category.lower() == "hot"
