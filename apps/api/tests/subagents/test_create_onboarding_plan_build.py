"""onboarding_plan_build: a kickoff plan for every won lead, once, never overwritten."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from tests.agents.leadgen_enrich_helpers import room_dataset
from tests.agents.seo_team_helpers import dataset_rows
from tests.harness_helpers import agent_call, run_agent


async def test_won_leads_get_one_plan_and_it_is_not_overwritten(tenant):
    leads = await room_dataset(tenant, "leads", [
        {"lead_id": "ld_w", "name": "Ridgeline Dental", "company": "Ridgeline Dental", "email": "hi@r.example", "industry": "dentist", "city": "pune", "status": "won"},
        {"lead_id": "ld_o", "name": "Open Co", "email": "o@o.example", "status": "open"}])
    plans = await room_dataset(tenant, "lead-onboarding")
    cfg = {"leads_dataset": leads, "onboarding_dataset": plans}
    async with agent_call(tenant, "onboarding_plan_build", config=cfg, persist=True) as call:
        out = await run_agent(call, [])
    assert len(out) == 1 and out[0].data["onboarding"]["first_search"] == "dentist in Pune"
    rows = await dataset_rows(plans)
    assert len(rows) == 1 and len(rows[0]["checklist"]) == 6
    async with agent_call(tenant, "onboarding_plan_build", config=cfg, persist=True) as call:
        again = await run_agent(call, [])
    assert again == [] and len(await dataset_rows(plans)) == 1
    assert check_output(call.manifest, out) == []
