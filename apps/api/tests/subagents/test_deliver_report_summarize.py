"""report_summarize: a markdown report computed from the real items; the narrative may only use computed numbers."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.platform.flow import FlowItem
from aentazo.services.text import numbers_in
from tests.fixtures.ops import LIVE
from tests.harness_helpers import agent_call, run_agent


async def test_report_summarize_builds_the_report_from_real_items(tenant):
    items = [
        FlowItem(title="Pune B.Tech guide", data={
            "publication": {"results": [], "live_url": f"{LIVE}/blog/pune"},
            "verification": {"url": f"{LIVE}/blog/pune", "passed": True, "http_status": 200, "mismatches": []}}),
        FlowItem(title="Riya Sharma", data={"category": "hot", "score": 85, "name": "Riya Sharma", "city": "pune",
                                            "owner": "pune-desk@college.example"}),
    ]
    async with agent_call(tenant, "report_summarize", shared={"report_facts": {"live_checks": 1}}) as call:
        out = await run_agent(call, items)
    assert out == items
    md = call.rctx.outputs["report"]
    assert "## Published" in md and f"({LIVE}/blog/pune)" in md
    assert "## Live verification: 1 of 1 passed" in md and "## Leads: 1 hot · 0 warm · 0 cold" in md
    assert "pune-desk@college.example" in md
    narrative = md.split("\n")[2]
    facts = "\n".join(md.split("\n")[3:]) + " ".join(i.title for i in items)
    assert numbers_in(narrative, significant_only=False) <= numbers_in(facts, significant_only=False), "no invented numbers"
    assert call.shared["report"]["facts"]["leads"] == 1
    assert check_output(call.manifest, out) == []
