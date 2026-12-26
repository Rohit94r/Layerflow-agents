"""Onboarding Desk ("lead_onboarding"): onboarding_plan_build → @self."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.harness.registry import get_registry
from tests.agents.leadgen_enrich_helpers import room_dataset
from tests.agents.seo_team_helpers import dataset_rows, run_team, team_context


async def test_a_won_lead_gets_a_plan(tenant):
    leads = await room_dataset(tenant, "leads", [{"lead_id": "ld_w", "name": "Ridgeline Dental", "email": "h@r.example", "status": "won"}])
    plans = await room_dataset(tenant, "lead-onboarding")
    async with team_context(tenant, "lead_onboarding", config={"leads_dataset": leads, "onboarding_dataset": plans}, persist=True) as (rctx, config):
        out = await run_team(rctx, config, [])
    assert len(out) == 1 and len(await dataset_rows(plans)) == 1
    assert rctx.step["team"]["shared"]["report_facts"]["onboarding_plans_new"] == 1
    assert check_output(get_registry().get("lead_onboarding"), out) == []
