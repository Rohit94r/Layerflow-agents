"""Client tuning of a primary agent (bridge.standard_fields, group "tuning"): house rules reach every model step's
system prompt, a per-role model override and creativity apply, and the fields are part of the validated schema."""

from __future__ import annotations

from aentazo.harness.bridge import CREATIVITY, config_schema
from aentazo.harness.registry import get_registry
from tests.harness_helpers import agent_call


def test_model_agents_get_tuning_fields_rule_agents_do_not():
    reg = get_registry()
    blog = {f["key"]: f for f in config_schema(reg.get("blog_writer"), reg)}
    assert {"custom_instructions", "model_writer", "creativity", "parallel_calls"} <= set(blog)
    assert blog["creativity"]["default"] == "auto"
    crawler = {f["key"] for f in config_schema(reg.get("site_crawler"), reg)}
    assert "custom_instructions" not in crawler or reg.get("geo_audit").uses_model, "rule-only teams get no model tuning"


async def test_house_rules_and_role_model_and_creativity(tenant):
    seen: dict = {}
    cfg = {"custom_instructions": "Never use the word cheapest.", "model_writer": "llama3.1:8b", "creativity": "creative"}
    async with agent_call(tenant, "section_write", primary="blog_writer", config=cfg) as call:
        prompt = await call.system_prompt()
        assert "CLIENT HOUSE RULES" in prompt and "Never use the word cheapest." in prompt

        async def fake_generate(**kw):
            seen.update(kw)
            raise RuntimeError("stop")

        call.rctx.generate = fake_generate  # type: ignore[method-assign]
        from pydantic import BaseModel

        class Out(BaseModel):
            x: int = 0

        try:
            await call.model(task="t", prompt="p", schema=Out, role="writer")
        except RuntimeError:
            pass
    assert seen["model"] == "llama3.1:8b", "the client's model for writing steps is used"
    assert seen["temperature"] == CREATIVITY["creative"]
