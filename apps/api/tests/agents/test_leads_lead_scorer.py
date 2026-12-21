"""Lead Scorer & Router (lead_scorer): deterministic rule score (same lead → same score), duplicate open lead −30,
routing by city; end to end through the Lead Room: the CRM push and notification wait for approval, then the
delivery is recorded on the lead."""

from __future__ import annotations

import copy
import json

from aentazo.harness.contracts import check_output
from aentazo.harness.registry import get_registry
from aentazo.platform.flow import FlowItem
from tests.agents.ops_helpers import crm_connection, leads_fields
from tests.agents.seo_team_helpers import dataset_rows, make_dataset, run_team, team_context
from tests.conftest import CRM_INBOX
from tests.harness_helpers import activate, agent_id

API = "/api/v1"
CFG = {"service_cities": ["pune", "mumbai"], "active_courses": ["mba", "btech"], "owners": ["Pune: pune-desk@college.example"],
       "default_owner": "admissions@college.example"}


def enquiry(**extra) -> FlowItem:
    sample = copy.deepcopy(get_registry().get("lead_scorer").sample_input["items"][0])
    sample["data"].update(extra)
    return FlowItem.from_dict(sample)


async def test_same_lead_same_score_and_duplicates_lose_points(tenant):
    ds = await make_dataset(tenant, "leads", "lead_id", leads_fields(), [])
    async with team_context(tenant, "lead_scorer", config={**CFG, "leads_dataset": ds}, persist=True) as (rctx, config):
        first = (await run_team(rctx, config, [enquiry()]))[0].data
        again = (await run_team(rctx, config, [enquiry()]))[0].data
        repeat = (await run_team(rctx, config, [enquiry(message="Calling again about the MBA")]))[0].data
    assert first["score"] == again["score"] == 100 and first["category"] == again["category"] == "hot"
    assert first["score_breakdown"] == again["score_breakdown"] and again["duplicate_of_open"] is False, "a re-run is not a duplicate"
    assert first["owner"] == "pune-desk@college.example" and first["reason"]
    assert repeat["duplicate_of_open"] is True and repeat["score"] == 75 and any("duplicate" in b for b in repeat["score_breakdown"])
    rows = await dataset_rows(ds)
    assert len(rows) == 1 and rows[0]["status"] == "open" and rows[0]["category"] == "hot"
    assert check_output(get_registry().get("lead_scorer"), [FlowItem(title="x", data=first)]) == []


async def test_cold_lead_and_default_owner(tenant):
    async with team_context(tenant, "lead_scorer", config=CFG) as (rctx, config):
        out = await run_team(rctx, config, [FlowItem(title="Walk-in", data={"name": "Walk-in", "email": "someone@gmail.com", "city": "jaipur",
                                                                            "course": "law", "source": "newsletter"})])
    d = out[0].data
    assert d["score"] == 0 and d["category"] == "cold" and d["owner"] == "admissions@college.example"
    assert d["score_breakdown"] == ["no scoring signal matched (+0)"]


async def test_lead_desk_end_to_end_with_approval(authed, worker):
    report = await activate(authed, "leads")
    scorer = agent_id(report, "lead_scorer")
    conn = await crm_connection(authed)
    agent = (await authed.get(f"{API}/agents/{scorer}")).json()
    r = await authed.patch(f"{API}/agents/{scorer}", json={"config": {**agent["config"], **CFG, "crm_connection": [conn]}})
    assert r.status_code == 200, r.text

    before = len(CRM_INBOX)
    sample = get_registry().get("lead_scorer").sample_input
    run = (await authed.post(f"{API}/agents/{scorer}/run", json={"input": sample})).json()
    await worker.drain()
    paused = (await authed.get(f"{API}/runs/{run['id']}")).json()
    assert paused["status"] == "awaiting_approval", paused
    assert len(CRM_INBOX) == before, "nothing reaches the CRM before approval"
    subs = {s["key"]: s["status"] for s in paused["steps"][0]["substeps"]}
    assert subs["lead_scorer"] == "succeeded" and subs["reason_write"] == "succeeded" and subs["crm_push"] == "awaiting_approval"

    assert (await authed.post(f"{API}/runs/{run['id']}/approve", json={"note": "ok"})).status_code == 200
    await worker.drain()
    done = (await authed.get(f"{API}/runs/{run['id']}")).json()
    assert done["status"] == "succeeded", done
    assert len(CRM_INBOX) == before + 1
    sent = json.loads(CRM_INBOX[-1].content)
    assert sent["category"] == "hot" and sent["score"] == 100 and sent["owner"] == "pune-desk@college.example"

    leads = (await authed.get(f"{API}/leads")).json()
    assert leads["stats"]["hot"] == 1 and leads["items"][0]["crm_status"] == "sent" and leads["items"][0]["score"] == 100
    events = (await authed.get(f"{API}/runs/{run['id']}/events")).json()["items"]
    types = [e["type"] for e in events]
    assert "approval.requested" in types and "substep.finished" in types


async def test_lead_scorer_full_team_classifies_personalises_and_keeps_the_score(tenant):
    """@self → classify_icp → personalise_names → reason_write: enrichment fields are carried, the score never moves."""
    ds = await make_dataset(tenant, "leads", "lead_id", leads_fields(), [])
    cdef = next(d for d in get_registry().teams["leads"].datasets if d["slug"] == "lead-classifications")
    cds = await make_dataset(tenant, "lead-classifications", "lead_id", [dict(f) for f in cdef["fields"]], [])
    cfg = {**CFG, "leads_dataset": ds, "classifications_dataset": cds, "icp_industries": ["software"], "icp_business_models": ["saas"]}
    kw = {"email_status": "valid_mx", "industry": "software", "company": "BRIGHTPATH SOFTWARE PVT. LTD."}
    async with team_context(tenant, "lead_scorer", config=cfg, persist=True) as (rctx, config):
        out = (await run_team(rctx, config, [enquiry(evidence="Contact us for a demo", **kw)]))[0].data
        again = (await run_team(rctx, config, [enquiry(**kw)]))[0].data
    assert out["score"] == again["score"] == 100 and out["category"] == "hot" and out["score_breakdown"] == again["score_breakdown"]
    assert out["first_name"] == "Riya" and out["company_short"] == "Brightpath Software"
    assert out["source_type"] == "webhook" and out["consent_basis"] == "inbound_enquiry"
    assert out["icp_class"].startswith("saas/")
    assert out["email_status"] == "valid_mx" and out["industry"] == "software" and out["evidence"] == "Contact us for a demo"
    assert out["reason"]
    rows = await dataset_rows(ds)
    assert len(rows) == 1 and rows[0]["first_name"] == "Riya" and rows[0]["consent_basis"] == "inbound_enquiry"
    assert rows[0]["icp_class"] == out["icp_class"] and rows[0]["score"] == 100 and rows[0]["email_status"] == "valid_mx"
    classes = await dataset_rows(cds)
    assert len(classes) == 1 and classes[0]["lead_id"] == out["lead_id"] and classes[0]["rules_matched"]


async def test_public_page_leads_keep_their_basis(tenant):
    ds = await make_dataset(tenant, "leads", "lead_id", leads_fields(), [])
    found = FlowItem(title="Acme", data={"name": "Acme", "email": "hello@acme-corp.example", "source": "public_page", "source_type": "directory",
                                         "evidence": "Email us at hello@acme-corp.example", "source_url": "https://dir.example/acme"})
    async with team_context(tenant, "lead_scorer", config={**CFG, "leads_dataset": ds}, persist=True) as (rctx, config):
        d = (await run_team(rctx, config, [found]))[0].data
    assert d["source_type"] == "directory" and d["consent_basis"] == "public_business_contact"
    rows = await dataset_rows(ds)
    assert rows[0]["consent_basis"] == "public_business_contact" and rows[0]["evidence"].startswith("Email us")
