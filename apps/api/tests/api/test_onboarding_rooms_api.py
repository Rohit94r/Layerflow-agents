"""Room-specific onboarding: the Lead Generation wizard activates only the leads room (empty datasets, "@slug"
defaults, mapped settings, approvals ON by default), never touches the SEO room, merges saved answers per room and is
workspace-scoped. The SEO wizard's behaviour is covered by test_onboarding_wizard_api.py (unchanged)."""

from __future__ import annotations

import httpx

from aentazo.api.teams import LEAD_ANSWER_KEYS, LEAD_ANSWER_TARGETS, clean_answers
from aentazo.core.db import session_factory
from aentazo.core.security import hash_password
from aentazo.harness.registry import get_registry
from aentazo.models import Tenant, User
from aentazo.platform.catalog import AGENT_KINDS

API = "/api/v1"
LEAD_AGENTS = {"lead_source_scout", "lead_finder", "lead_enricher", "lead_scorer", "outreach_composer", "lead_report"}

ANSWERS = {
    "business_name": "Brightpath Software", "description": "We sell workflow software to clinics.", "ideal_customer": "Clinic owners",
    "lead_icp_industries": ["Healthcare", "Dental"], "lead_business_models": ["saas", "agency", "bogus"],
    "lead_decision_roles": ["owner", "director"], "lead_start_urls": ["https://directory.example.com/clinics"],
    "lead_search_queries": ["dental clinic software"], "lead_maps_queries": ["dental clinics in Pune"], "lead_region": "IN",
    "lead_budget_threshold": "250000", "lead_high_intent_sources": ["apply_form"], "lead_max_timeline_days": 45,
    "lead_owners": ["pune: pune@brightpath.example"], "lead_default_owner": "sales@brightpath.example", "lead_crm_min_category": "hot",
    "lead_sender_name": "Riya", "lead_sender_email": "riya@brightpath.example", "lead_sender_company": "Brightpath",
    "lead_tone": "direct", "lead_cta": "Book a call", "lead_offer": "A free workflow audit", "cities": ["Pune"],
    "lead_weekly_intel": True, "unknown_key": "dropped", "lead_unknown": "dropped",
}


async def _agents(c) -> dict[str, dict]:
    r = await c.get(f"{API}/agents")
    assert r.status_code == 200, r.text
    body = r.json()
    items = body if isinstance(body, list) else body.get("items") or body.get("agents") or []
    return {a["kind"]: a for a in items}


async def _apply(c, answers, **extra):
    return await c.post(f"{API}/onboarding/apply", json={"website": "brightpath.example.com", "teams": ["leads"], "room": "leads", "answers": answers, **extra})


def test_every_lead_answer_key_is_declared_and_mapped():
    assert LEAD_ANSWER_KEYS >= set(LEAD_ANSWER_TARGETS)
    assert all(k.startswith("lead_") for k in LEAD_ANSWER_KEYS)
    assert clean_answers({"lead_unknown": "x", "lead_tone": "direct"}) == {"lead_tone": "direct"}
    assert clean_answers({"lead_budget_threshold": "abc", "lead_approve_notify": False}) == {"lead_approve_notify": False}


async def test_leads_only_activates_the_leads_room_with_defaults_and_mapped_settings(authed):
    r = await _apply(authed, ANSWERS)
    assert r.status_code == 200, r.text
    reports = r.json()["reports"]
    assert [rep["team"] for rep in reports] == ["leads"], "only the selected room is installed"
    assert all(d["created"] for d in reports[0]["datasets"]) and reports[0]["datasets"]
    agents = await _agents(authed)
    assert set(agents) <= LEAD_AGENTS and "lead_scorer" in agents and "lead_finder" in agents, "no SEO agent is created"

    scorer = (await authed.get(f"{API}/agents/{agents['lead_scorer']['id']}")).json()["config"]
    assert scorer["budget_threshold"] == 250000 and scorer["default_owner"] == "sales@brightpath.example"
    assert scorer["crm_min_category"] == "hot" and scorer["owners"] == ["pune: pune@brightpath.example"]
    assert scorer["high_intent_sources"] == ["apply_form"] and scorer["service_cities"] == ["Pune"]
    assert scorer["leads_dataset"], "the @leads default is filled"
    assert scorer["approve_crm_push"] is True and scorer["approve_notify"] is True
    finder = (await authed.get(f"{API}/agents/{agents['lead_finder']['id']}")).json()["config"]
    assert finder["start_urls"] == ["https://directory.example.com/clinics"] and finder["leads_dataset"]
    if "icp_business_models" in {f["key"] for f in AGENT_KINDS["lead_scorer"].config_schema}:
        assert scorer["icp_business_models"] == ["saas", "agency"], "options outside the setting are dropped"
        assert scorer["icp_industries"] == ["Healthcare", "Dental"]
    if "outreach_composer" in agents:
        out = (await authed.get(f"{API}/agents/{agents['outreach_composer']['id']}")).json()["config"]
        assert out["sender_email"] == "riya@brightpath.example" and out["tone"] == "direct" and out["approve_outreach"] is True

    team = (await authed.get(f"{API}/teams/leads")).json()
    assert team["datasets"] and all(d["records"] == 0 for d in team["datasets"])

    cat = (await authed.get(f"{API}/onboarding/catalog")).json()
    assert cat["onboarding"]["rooms"] == ["leads"] and "unknown_key" not in cat["onboarding"]["answers"]
    assert "lead_unknown" not in cat["onboarding"]["answers"] and cat["onboarding"]["answers"]["lead_tone"] == "direct"
    assert next(x for x in cat["rooms"] if x["key"] == "leads")["activated"] is True
    assert next(x for x in cat["rooms"] if x["key"] == "seo")["activated"] is False


async def test_approvals_can_be_switched_off_by_the_answers(authed):
    r = await _apply(authed, {"lead_approve_crm_push": False, "lead_approve_notify": False, "lead_approve_outreach": False})
    assert r.status_code == 200, r.text
    agents = await _agents(authed)
    scorer = (await authed.get(f"{API}/agents/{agents['lead_scorer']['id']}")).json()["config"]
    assert scorer["approve_crm_push"] is False and scorer["approve_notify"] is False
    if "outreach_composer" in agents:
        out = (await authed.get(f"{API}/agents/{agents['outreach_composer']['id']}")).json()["config"]
        assert out["approve_outreach"] is False and out["approve_notify"] is False


async def test_leads_only_leaves_an_active_seo_room_untouched_and_keeps_its_answers(authed):
    seo = await authed.post(f"{API}/onboarding/apply", json={"website": "brightpath.example.com", "teams": ["seo"], "cities": ["pune"],
                                                              "answers": {"business_name": "Brightpath", "cities": ["Pune"], "tone": "friendly"}})
    assert seo.status_code == 200, seo.text
    before = {k: (a["id"], a.get("version"), a.get("config")) for k, a in (await _agents(authed)).items()}
    assert "blog_writer" in before
    detail_before = {k: (await authed.get(f"{API}/agents/{v[0]}")).json()["config"] for k, v in before.items()}

    r = await _apply(authed, ANSWERS)
    assert r.status_code == 200, r.text
    after = await _agents(authed)
    for key, (agent_id, version, _) in before.items():
        assert after[key]["id"] == agent_id and after[key].get("version") == version, f"{key} was reinstalled or re-versioned"
        assert (await authed.get(f"{API}/agents/{agent_id}")).json()["config"] == detail_before[key], f"{key} settings changed"
    assert set(after) - set(before) <= LEAD_AGENTS

    cat = (await authed.get(f"{API}/onboarding/catalog")).json()
    saved = cat["onboarding"]["answers"]
    assert saved["tone"] == "friendly" and saved["business_name"] == "Brightpath Software", "SEO answers are merged, not overwritten"
    assert saved["lead_tone"] == "direct"
    assert set(cat["onboarding"]["rooms"]) == {"seo", "leads"}

    # re-running SEO onboarding keeps the saved lead answers
    again = await authed.post(f"{API}/onboarding/apply", json={"website": "brightpath.example.com", "teams": ["seo"], "answers": {"tone": "professional"}})
    assert again.status_code == 200, again.text
    kept = (await authed.get(f"{API}/onboarding/catalog")).json()["onboarding"]["answers"]
    assert kept["lead_tone"] == "direct" and kept["tone"] == "professional"


async def test_lead_draft_is_separate_from_the_seo_draft(authed):
    await authed.post(f"{API}/onboarding/draft", json={"website": "a.example.com", "answers": {"tone": "friendly"}, "rooms": ["seo"], "step": 2})
    d = await authed.post(f"{API}/onboarding/draft", json={"website": "b.example.com", "answers": {"lead_tone": "direct", "bad": 1}, "rooms": ["leads"], "step": 3})
    assert d.status_code == 200 and d.json()["draft"]["answers"] == {"lead_tone": "direct"}
    cat = (await authed.get(f"{API}/onboarding/catalog")).json()
    assert cat["draft"]["answers"] == {"tone": "friendly"} and cat["draft"]["step"] == 2
    assert cat["draft_leads"]["answers"] == {"lead_tone": "direct"} and cat["draft_leads"]["step"] == 3
    assert not any(a["kind"] in LEAD_AGENTS for a in (await _agents(authed)).values()), "a draft activates nothing"
    await _apply(authed, {"lead_tone": "direct"})
    cat = (await authed.get(f"{API}/onboarding/catalog")).json()
    assert cat["draft_leads"] is None and cat["draft"] is not None, "completing leads clears only the leads draft"


async def test_weekly_intel_toggle_enables_the_schedule(authed):
    on = await _apply(authed, {"lead_weekly_intel": True})
    assert on.status_code == 200, on.text
    pipes = (await authed.get(f"{API}/pipelines")).json()
    items = pipes if isinstance(pipes, list) else pipes.get("items") or []
    intel = [p for p in items if p["name"] == "Lead Intelligence (weekly)"]
    if intel:  # needs lead_source_scout registered
        assert intel[0]["enabled"] is True
        await _apply(authed, {"lead_weekly_intel": False})
        items2 = (await authed.get(f"{API}/pipelines")).json()
        items2 = items2 if isinstance(items2, list) else items2.get("items") or []
        assert [p for p in items2 if p["name"] == "Lead Intelligence (weekly)"][0]["enabled"] is False


async def test_lead_onboarding_is_workspace_scoped(authed, client):
    await _apply(authed, ANSWERS)
    async with session_factory()() as db:
        t = Tenant(slug="other", name="Other", domain="other.example.com", timezone="UTC", settings={}, plan="enterprise")
        db.add(t)
        await db.flush()
        db.add(User(tenant_id=t.id, email="o@other.example", name="O", role="owner", password_hash=hash_password("another-long-pass1")))
        await db.commit()
    from aentazo.main import app
    from tests.conftest import login

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as other:
        await login(other, "o@other.example", "another-long-pass1")
        cat = (await other.get(f"{API}/onboarding/catalog")).json()
        assert cat["onboarding"] is None and cat["draft_leads"] is None and cat["answers"] == {}
        assert all(not r["activated"] for r in cat["rooms"])
        assert not await _agents(other)


def test_leads_room_is_registered():
    assert "leads" in get_registry().teams
