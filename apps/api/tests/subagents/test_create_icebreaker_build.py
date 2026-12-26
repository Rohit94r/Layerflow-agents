"""icebreaker_build: an opening line and talking points from known facts only; nothing guessed."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.leads.icebreaker import build
from aentazo.platform.flow import FlowItem
from tests.harness_helpers import agent_call, run_agent


def test_line_uses_only_known_facts():
    line, pts = build({"company_short": "Ridgeline Dental", "city": "pune", "industry": "Dentist", "rating": 4.6, "reviews": 120})
    assert line == "I noticed Ridgeline Dental is listed under dentist in Pune." and "Rated 4.6 stars from 120 reviews" in pts
    assert build({"company": "Quiet Co"}) == (None, []), "nothing known, nothing said"
    line, _ = build({"company": "Acme", "intent_signal": {"title": "Looking for a CRM", "url": "u"}})
    assert "Looking for a CRM" in line


async def test_icebreaker_build_sets_fields_and_flags_nothing(tenant):
    items = [FlowItem(title="a", data={"lead_id": "ld_1", "company": "Ridgeline Dental", "city": "pune", "industry": "dentist"}),
             FlowItem(title="b", data={"lead_id": "ld_2", "company": "Quiet Co"})]
    async with agent_call(tenant, "icebreaker_build", config={}) as call:
        out = await run_agent(call, items)
    assert out[0].data["icebreaker"] and out[0].data["talking_points"] and out[1].data["icebreaker"] is None
    assert call.shared["report_facts"] == {"icebreakers_written": 1, "leads_without_enough_facts": 1}
    assert check_output(call.manifest, out) == []
