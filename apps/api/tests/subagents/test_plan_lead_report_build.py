"""lead_report_build: counts from the room's own datasets; zeros on an empty room; another workspace's rows never appear."""

from __future__ import annotations

from aentazo.core.db import session_factory
from aentazo.harness.contracts import check_output
from aentazo.models import Dataset
from aentazo.platform.datasets import upsert_record
from tests.agents.ops_helpers import leads_fields
from tests.agents.seo_team_helpers import make_dataset
from tests.harness_helpers import agent_call, run_agent

SETTING_FOR = {"leads": "leads_dataset", "lead-sources": "sources_dataset", "lead-enrichment-log": "enrichment_dataset",
               "lead-classifications": "classifications_dataset", "lead-outreach-campaigns": "campaigns_dataset",
               "lead-outreach-messages": "messages_dataset", "lead-proposals": "proposals_dataset", "lead-social-signals": "signals_dataset"}


async def room(tenant, rows: dict[str, list[dict]]) -> dict[str, str]:
    """Create the room's datasets (fields as in leads.yaml) with the given rows; returns the settings for the agent."""
    from aentazo.harness.registry import get_registry

    team = get_registry().teams["leads"]
    cfg = {}
    for d in team.datasets:
        if d["slug"] in SETTING_FOR:
            cfg[SETTING_FOR[d["slug"]]] = await make_dataset(tenant, d["slug"], d["key_field"], [dict(f) for f in d["fields"]],
                                                              rows.get(d["slug"], []))
    return cfg


SEEDED = {
    "leads": [
        {"lead_id": "l1", "name": "A", "category": "hot", "source": "apply_form", "owner": "pune@x.example", "email": "a@a.example",
         "email_status": "valid_mx", "first_name": "A", "phone": "+912025678900", "website": "https://a.example", "city": "pune",
         "icp_class": "saas/product/strong", "missing_fields": ["industry"], "enrichment_attempts": ["x"]},
        {"lead_id": "l2", "name": "B", "category": "hot", "source": "directory", "email": "b@b.example", "email_status": "no_mx"},
        {"lead_id": "l3", "name": "C", "category": "warm", "source": "directory", "owner": "pune@x.example", "email_status": "valid_mx",
         "email": "c@c.example", "enrichment_attempts": ["x"], "outreach_status": "sent"},
        {"lead_id": "l4", "name": "D", "category": "cold", "source": "directory", "email": "d@d.example"},
    ],
    "lead-outreach-messages": [{"message_id": "m1", "status": "draft"}, {"message_id": "m2", "status": "sent"}, {"message_id": "m3", "status": "sent"}],
    "lead-outreach-campaigns": [{"campaign_id": "c1", "status": "draft"}, {"campaign_id": "c2", "status": "created"}],
    "lead-proposals": [{"proposal_id": "p1", "status": "draft"}],
    "lead-social-signals": [{"signal_id": "s1", "intent": "high", "status": "new"}, {"signal_id": "s2", "intent": "low"}],
    "lead-classifications": [{"lead_id": "l1"}],
}


async def test_lead_report_build_counts_the_seeded_room(tenant):
    cfg = await room(tenant, SEEDED)
    async with agent_call(tenant, "lead_report_build", config=cfg, persist=True) as call:
        out = await run_agent(call, [])
    rep = call.shared["lead_report"]
    assert (rep["leads_total"], rep["hot"], rep["warm"], rep["cold"]) == (4, 2, 1, 1)
    assert rep["by_source"] == ["directory: 3", "apply_form: 1"]
    assert rep["by_owner"] == ["pune@x.example: 2", "unassigned: 2"] and rep["by_icp_class"][0] == "unclassified: 3"
    assert rep["emails_verified"] == 2
    assert rep["enriched_leads"] == 2 and rep["enrichment_coverage"] == 25.0, "only l3 is enriched with nothing missing"
    assert rep["enrichment_per_field"]["email"] == 100.0 and rep["enrichment_per_field"]["website"] == 25.0
    assert (rep["outreach_drafted"], rep["outreach_sent"], rep["campaigns"], rep["proposals"], rep["social_signals"]) == (1, 2, 2, 1, 2)
    assert rep["pending_approvals"] == 0 and rep["classified"] == 1
    assert "1 hot lead(s) have no first name" in rep["pending_actions"]
    assert "1 campaign(s) are drafted and not created yet" in rep["pending_actions"]
    assert "1 high-intent signal(s) to review" in rep["pending_actions"]
    assert call.shared["report_facts"]["hot"] == 2 and call.shared["report_facts"]["leads_total"] == 4
    assert check_output(call.manifest, out) == []


async def test_empty_room_reports_zeros_and_invents_nothing(tenant):
    cfg = await room(tenant, {})
    async with agent_call(tenant, "lead_report_build", config=cfg, persist=True) as call:
        await run_agent(call, [])
    rep = call.shared["lead_report"]
    assert rep["leads_total"] == 0 and rep["enrichment_coverage"] == 0.0 and rep["pending_actions"] == [] and rep["by_source"] == []
    assert all(v == 0.0 for v in rep["enrichment_per_field"].values())
    async with agent_call(tenant, "lead_report_build", config={}, persist=True) as call:  # no datasets configured at all
        await run_agent(call, [])
    assert call.shared["lead_report"]["leads_total"] == 0


async def test_another_workspace_rows_never_appear(tenant):
    from tests.test_platform_ops import make_tenant

    other = await make_tenant("beta", email="o@beta.example")
    await make_dataset(other, "leads", "lead_id", leads_fields(), [{"lead_id": "zz", "category": "hot", "source": "beta"}] * 1
                       + [{"lead_id": "zy", "category": "hot", "source": "beta"}])
    cfg = await room(tenant, {"leads": [{"lead_id": "l1", "category": "warm"}]})
    async with agent_call(tenant, "lead_report_build", config=cfg, persist=True) as call:
        await run_agent(call, [])
    assert call.shared["lead_report"]["leads_total"] == 1 and call.shared["lead_report"]["hot"] == 0
    # even when a foreign dataset id is configured the tool refuses to read it
    foreign = await make_dataset(other, "leads2", "lead_id", leads_fields(), [{"lead_id": "q", "category": "hot"}])
    async with agent_call(tenant, "lead_report_build", config={"leads_dataset": foreign}, persist=True) as call:
        try:
            await run_agent(call, [])
        except Exception:
            return
    assert call.shared["lead_report"]["leads_total"] == 0, "a dataset of another workspace is never read"
