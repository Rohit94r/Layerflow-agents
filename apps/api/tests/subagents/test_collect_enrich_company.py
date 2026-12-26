"""enrich_company: published company facts from the lead's own website (JSON-LD + contact page), only empty fields filled,
every attempt logged, nothing invented when the site is down or states nothing."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.platform.flow import FlowItem
from tests.fixtures.leadgen_sites import BRIGHTPATH, DOWNCO, QUIETCO
from tests.harness_helpers import agent_call, run_agent


def lead(website, **kw):
    return FlowItem(title="L", url="https://src.example/x", data={"name": "L", "company": "L", "website": website,
                                                                    "source_url": "https://src.example/x", **kw})


def by_field(item):
    return {a["field"]: a for a in item.data["enrichment_attempts"]}


async def test_enrich_company_reads_json_ld_and_contact_page(tenant):
    async with agent_call(tenant, "enrich_company", config={"max_pages_per_company": 3}) as call:
        out = await run_agent(call, [lead(BRIGHTPATH)])
    d = out[0].data
    assert d["industry"] == "Management consulting" and d["company_size"] == "11-50" and d["city"] == "Pune"
    assert d["linkedin_url"] == "https://www.linkedin.com/company/brightpath-consulting", "company page only, never a personal profile"
    assert d["email"] == "hello@brightpath.example" and d["phone"] == "+91 20 5550 0199"
    att = by_field(out[0])
    assert all(a["step"] == "website" and a["outcome"] == "found" for a in att.values()), att
    assert att["email"]["source_url"] in (BRIGHTPATH + "/contact", BRIGHTPATH + "/")
    assert check_output(call.manifest, out) == []


async def test_enrich_company_never_overwrites_and_never_invents(tenant):
    async with agent_call(tenant, "enrich_company", config={}) as call:
        out = await run_agent(call, [lead(BRIGHTPATH, industry="Education", email="own@brightpath.example"), lead(QUIETCO)])
    assert out[0].data["industry"] == "Education" and out[0].data["email"] == "own@brightpath.example", "earlier value wins"
    assert "industry" not in by_field(out[0]) and "email" not in by_field(out[0])
    quiet = out[1].data
    assert not any(quiet.get(f) for f in ("industry", "company_size", "linkedin_url", "email", "phone", "city")), "empty stays empty"
    assert {a["outcome"] for a in by_field(out[1]).values()} == {"not_found"}


async def test_enrich_company_site_down_and_no_website(tenant):
    async with agent_call(tenant, "enrich_company", config={}) as call:
        out = await run_agent(call, [lead(DOWNCO), lead(None)])
    assert {a["outcome"] for a in by_field(out[0]).values()} == {"error"}
    assert {a["outcome"] for a in by_field(out[1]).values()} == {"skipped"}
    assert not any(out[0].data.get(f) for f in ("industry", "email", "phone", "company_size"))


async def test_enrich_company_respects_the_page_budget_and_the_switch(tenant):
    async with agent_call(tenant, "enrich_company", config={"max_pages_per_company": 1}) as call:
        out = await run_agent(call, [lead(BRIGHTPATH)])
        assert BRIGHTPATH + "/contact" not in call.scratch["html"], "only the home page was read"
    assert out[0].data["industry"] == "Management consulting" and not out[0].data.get("email")
    async with agent_call(tenant, "enrich_company", config={"enrich_from_website": False}) as call:
        out = await run_agent(call, [lead(BRIGHTPATH)])
    assert {a["outcome"] for a in by_field(out[0]).values()} == {"skipped"} and not out[0].data.get("industry")
