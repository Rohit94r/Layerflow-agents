"""intent_to_lead: posts on a company's own site become prospects; platform posts never do; named leads get a boost."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.leads.intent import candidate, is_platform, match_leads
from aentazo.platform.flow import FlowItem
from tests.agents.leadgen_enrich_helpers import room_dataset
from tests.agents.seo_team_helpers import dataset_rows
from tests.harness_helpers import agent_call, run_agent


def signal(url, title, intent="high", snippet=""):
    return FlowItem(title=title, url=url, text=snippet, data={"signal_id": "sg_" + url[-6:], "url": url, "title": title, "intent": intent, "snippet": snippet})


def test_platform_posts_never_become_prospects():
    assert is_platform("https://www.reddit.com/r/startups/x") and is_platform("https://hnrss.org/jobs")
    assert candidate({"url": "https://www.reddit.com/r/x/1", "title": "Looking for a CRM"}) is None
    c = candidate({"url": "https://acme-widgets.example/careers/crm", "title": "Hiring a CRM admin", "intent": "high"})
    assert c["website"] == "https://acme-widgets.example" and c["name"] == "acme-widgets.example" and c["intent"] == "high"


def test_a_signal_names_a_lead_by_domain_or_full_company_name():
    leads = [{"lead_id": "a", "website": "https://acme-widgets.example", "name": "Acme"},
             {"lead_id": "b", "name": "Bright Path Consulting"}, {"lead_id": "c", "name": "Co"}]
    sigs = [{"title": "acme-widgets.example is looking for a CRM", "url": "https://x.example/1", "intent": "medium"},
            {"title": "Bright Path Consulting needs an alternative to X", "url": "https://x.example/2", "intent": "high"}]
    assert set(match_leads(sigs, leads)) == {"a", "b"}


async def test_intent_to_lead_makes_prospects_and_boosts_existing_leads(tenant):
    ds = await room_dataset(tenant, "leads", [{"lead_id": "ld_1", "name": "Bright Path Consulting", "status": "open", "email": "a@bp.example"}])
    items = [signal("https://acme-widgets.example/careers/crm", "We are hiring a CRM admin", "high"),
             signal("https://www.reddit.com/r/x/comments/1", "Looking for a CRM", "high"),
             signal("https://forum.example/p/9", "Bright Path Consulting: any alternative to our CRM?", "medium"),
             signal("https://acme-widgets.example/blog/low", "Weekend post", "low")]
    async with agent_call(tenant, "intent_to_lead", config={"leads_dataset": ds}, persist=True) as call:
        out = await run_agent(call, items)
    new = [i for i in out if not i.data.get("signal_id")]
    assert [i.data["website"] for i in new] == ["https://acme-widgets.example", "https://forum.example"], "reddit and the low post make no prospect"
    assert all(i.data["source_type"] == "intent" and i.data["evidence"] for i in new)
    row = next(r for r in await dataset_rows(ds) if r["key"] == "ld_1")
    assert row["intent"] == "medium" and "Bright Path" in row["intent_signal"]
    assert check_output(call.manifest, out) == []


async def test_no_signals_means_no_work(tenant):
    async with agent_call(tenant, "intent_to_lead", config={}) as call:
        assert await run_agent(call, [FlowItem(title="x")]) and call.rctx.tool_calls == 0
