"""intent_classify: deterministic intent with a reason; contract-valid output; no tools, no model."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.platform.flow import FlowItem
from tests.harness_helpers import agent_call, run_agent


async def test_intent_classify_rules_are_deterministic(tenant):
    keywords = ["mba fees in pune", "best btech colleges in delhi", "how to prepare for jee", "amity university login"]
    async with agent_call(tenant, "intent_classify") as call:
        out = await run_agent(call, [FlowItem(title=k, data={"keyword": k}) for k in keywords])
        again = await run_agent(call, [FlowItem(title=k, data={"keyword": k}) for k in keywords])
    assert [o.data["intent"] for o in out] == ["transactional", "commercial", "informational", "navigational"]
    assert [o.data["intent"] for o in out] == [o.data["intent"] for o in again]
    assert all(o.data["intent_reason"] for o in out)
    assert check_output(call.manifest, out) == []
    assert call.rctx.tool_calls == 0 and call.rctx.model_calls == 0
