"""competitor_terms: distinctive terms from competitor pages are added; existing keywords pass through unchanged."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.platform.flow import FlowItem
from tests.harness_helpers import agent_call, run_agent


async def test_competitor_terms_adds_distinctive_terms(tenant):
    seed = [FlowItem(title="btech fees in pune", data={"keyword": "btech fees in pune", "source": "template"})]
    cfg = {"competitor_urls": ["https://competitor.example.com/a", "https://competitor.example.com/b"]}
    async with agent_call(tenant, "competitor_terms", config=cfg) as call:
        out = await run_agent(call, seed)
    assert out[0].data["keyword"] == "btech fees in pune"
    added = {o.data["keyword"] for o in out[1:]}
    assert {"hostel facilities", "lateral entry"} <= added
    assert all(o.data["source"] == "competitor" for o in out[1:])
    assert call.rctx.tool_calls == 2
    assert check_output(call.manifest, out) == []


async def test_competitor_terms_without_pages_is_a_no_op(tenant):
    seed = [FlowItem(title="x", data={"keyword": "x"})]
    async with agent_call(tenant, "competitor_terms", config={}) as call:
        out = await run_agent(call, seed)
    assert out == seed and call.rctx.tool_calls == 0 and call.notes
