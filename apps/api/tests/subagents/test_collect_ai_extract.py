"""ai_extract: the named fields from the page text; unknown values stay null; nothing configured → no model call."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.platform.flow import FlowItem
from tests.harness_helpers import agent_call, run_agent

PAGE = "Name: Alpha Institute\nCity: Pune\nFees: 250000\nAbout: engineering and management programmes"


async def test_ai_extract_fills_named_fields_and_leaves_unknown_null(tenant):
    item = FlowItem(title="Alpha Institute", text=PAGE, url="https://colleges.example.com/c/alpha")
    async with agent_call(tenant, "ai_extract", config={"extract_fields": ["name", "city", "fees", "ranking"]}) as call:
        out = await run_agent(call, [item])
    fields = out[0].data["fields"]
    assert fields["name"] == "Alpha Institute" and fields["city"] == "Pune"
    assert fields["fees"] == 250000 and fields["ranking"] is None, "never guessed"
    assert call.rctx.model_calls == 1
    assert check_output(call.manifest, out) == []


async def test_ai_extract_without_fields_is_a_no_op(tenant):
    item = FlowItem(title="x", text=PAGE)
    async with agent_call(tenant, "ai_extract", config={}) as call:
        out = await run_agent(call, [item])
    assert out == [item] and "fields" not in item.data and call.rctx.model_calls == 0
