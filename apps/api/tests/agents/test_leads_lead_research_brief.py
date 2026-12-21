"""Research Brief ("lead_research_brief"): icebreaker_build → @self."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.harness.registry import get_registry
from aentazo.platform.flow import FlowItem
from tests.agents.seo_team_helpers import run_team, team_context


async def test_brief_writes_lines_and_flags_leads_with_too_little_to_say(tenant):
    items = [FlowItem(title="a", data={"lead_id": "1", "company": "Ridgeline Dental", "city": "pune", "industry": "dentist", "email": "a@r.example"}),
             FlowItem(title="b", data={"lead_id": "2", "company": "Quiet Co", "email": "q@q.example"})]
    async with team_context(tenant, "lead_research_brief", config={}, persist=True) as (rctx, config):
        out = await run_team(rctx, config, items)
    assert out[0].data["icebreaker"] and out[1].data["icebreaker"] is None and "needs_more_facts" in out[1].flags
    assert rctx.step["team"]["shared"]["report_facts"]["leads_personalised"] == 1
    assert check_output(get_registry().get("lead_research_brief"), out) == []
