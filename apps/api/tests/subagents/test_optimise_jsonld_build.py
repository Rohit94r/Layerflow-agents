"""jsonld_build: Article / CollectionPage / FAQPage / BreadcrumbList from real item data; every block valid; re-running
replaces blocks instead of duplicating them."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.seo import schema as sc
from aentazo.platform.flow import FlowItem
from tests.harness_helpers import agent_call, run_agent

SITE = "https://collegeapplier.example.com"


def blog() -> FlowItem:
    return FlowItem(title="B.Tech fees in Pune: what changed this year", formats={"article": "Fees rose 12% in Pune."},
                    published_at="2026-11-20T08:00:00+00:00", data={
                        "page_type": "blog", "course": "btech", "city": "pune", "parent_url": f"{SITE}/btech-colleges",
                        "seo": {"canonical_url": f"{SITE}/blog/btech-fees-pune", "meta_description": "Fees rose in Pune.", "keywords": ["btech"]},
                        "faq": [{"q": "How much are B.Tech fees in Pune?", "a": "Alpha Institute charges 250000 in total."}]})


def listing() -> FlowItem:
    return FlowItem(title="B.Tech colleges in Pune", data={
        "page_type": "listing", "course": "btech", "city": "pune", "target_url": f"{SITE}/btech-colleges-in-pune",
        "canonical": f"{SITE}/btech-colleges-in-pune", "parent_url": f"{SITE}/btech-colleges",
        "local_records": [{"name": "Alpha Institute", "website": "https://alpha.example.edu"}, {"name": "Beta College"}]})


async def test_jsonld_blocks_are_valid_and_complete(tenant):
    async with agent_call(tenant, "jsonld_build", config={"brand_name": "CollegeApplier"}) as call:
        out = await run_agent(call, [blog(), listing(), FlowItem(title="No url")])
    types0 = [b["@type"] for b in out[0].data["seo"]["json_ld"]]
    assert types0 == ["Article", "FAQPage", "BreadcrumbList"]
    types1 = [b["@type"] for b in out[1].data["seo"]["json_ld"]]
    assert types1 == ["CollectionPage", "BreadcrumbList"]
    crumbs = out[1].data["seo"]["json_ld"][1]["itemListElement"]
    assert [c["item"] for c in crumbs] == [f"{SITE}/", f"{SITE}/btech-colleges", f"{SITE}/btech-colleges-in-pune"]
    for it in out[:2]:
        assert all(not r["issues"] for r in sc.validate(it.data["seo"]["json_ld"])), sc.validate(it.data["seo"]["json_ld"])
    assert "seo" not in out[2].data
    assert check_output(call.manifest, out) == []


async def test_jsonld_rerun_does_not_duplicate(tenant):
    async with agent_call(tenant, "jsonld_build") as call:
        once = await run_agent(call, [listing()])
        twice = await run_agent(call, once)
    assert len(twice[0].data["seo"]["json_ld"]) == len(once[0].data["seo"]["json_ld"]) == 2


def test_validator_rejects_invented_fields_and_bad_urls():
    bad = {"@context": "https://schema.org", "@type": "Article", "headline": "x", "author": {"@type": "Organization", "name": "A"},
           "publisher": {"@type": "Organization", "name": "A"}, "datePublished": "yesterday",
           "mainEntityOfPage": {"@type": "WebPage", "@id": "/relative"}, "ranking": 1}
    issues = sc.validate_block(bad)
    assert any("unknown field" in i for i in issues) and any("ISO-8601" in i for i in issues) and any("@id" in i for i in issues)
