"""Schema & Structured Data ("schema_agent") as its team (jsonld_build → @self): JSON-LD is built from the item's real
data (Article for blogs; CollectionPage + ItemList, FAQPage and BreadcrumbList for city pages), every block that
remains validates against the schema.org rules, and invalid blocks are removed and reported, never published."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.harness.registry import get_registry
from aentazo.seo import schema as sc
from aentazo.platform.flow import FlowItem
from tests.agents.seo_team_helpers import SITE, run_team, team_context


def items() -> list[FlowItem]:
    blog = FlowItem(
        title="Best btech colleges in Pune: fees and placements",
        summary="How btech colleges in Pune compare on fees, placements and entrance exams.",
        formats={"article": "# Best btech colleges in Pune\n\nBtech colleges in Pune compare on fees and placements."},
        data={"page_type": "blog", "course": "btech", "city": "pune", "parent_url": f"{SITE}/btech-colleges",
              "seo": {"canonical_url": f"{SITE}/blog/best-btech-colleges-in-pune", "keywords": ["btech colleges pune"],
                      "meta_description": "Compare btech colleges in Pune by fees, placement rates and the entrance exams they accept.",
                      "json_ld": [{"@type": "Product", "name": "Leftover widget"},
                                  {"@context": "https://schema.org", "@type": "FAQPage",
                                   "mainEntity": [{"@type": "Question", "name": "What are the fees?"}]}]}})
    listing = FlowItem(
        title="B.Tech colleges in Pune",
        data={"page_type": "listing", "course": "btech", "city": "pune", "target_url": f"{SITE}/btech-colleges-in-pune",
              "parent_url": f"{SITE}/btech-colleges",
              "local_records": [{"name": "Alpha Institute", "website": "https://alpha.example.edu", "fees_total": 250000},
                                {"name": "Beta College", "fees_total": 300000}],
              "faq": [{"q": "Which entrance exams do Pune colleges accept?", "a": "The colleges listed accept JEE Main and MHT-CET."},
                      {"q": "Question without an answer", "a": ""}]})
    return [blog, listing]


async def test_schema_agent_keeps_only_valid_jsonld(tenant):
    async with team_context(tenant, "schema_agent", config={"brand_name": "CollegeApplier"}) as (rctx, cfg):
        out = await run_team(rctx, cfg, items())
    blog, listing = out

    blog_types = {b["@type"] for b in blog.data["seo"]["json_ld"]}
    assert blog_types == {"Article", "BreadcrumbList"}
    issues = blog.data["seo"]["schema_issues"]
    assert any(i.startswith("Product:") for i in issues) and any(i.startswith("FAQPage:") for i in issues)
    assert "schema_invalid" in blog.flags

    listing_types = {b["@type"] for b in listing.data["seo"]["json_ld"]}
    assert {"CollectionPage", "FAQPage", "BreadcrumbList"} <= listing_types
    assert listing.data["seo"]["schema_issues"] == [] and "schema_invalid" not in listing.flags
    faq = next(b for b in listing.data["seo"]["json_ld"] if b["@type"] == "FAQPage")
    assert len(faq["mainEntity"]) == 1, "a question without an answer is never published"
    crumbs = next(b for b in listing.data["seo"]["json_ld"] if b["@type"] == "BreadcrumbList")["itemListElement"]
    assert [c["item"] for c in crumbs] == [f"{SITE}/", f"{SITE}/btech-colleges", f"{SITE}/btech-colleges-in-pune"]

    for it in out:
        assert all(not r["issues"] for r in sc.validate(it.data["seo"]["json_ld"])), "every remaining block validates"
    assert check_output(get_registry().get("schema_agent"), out) == []
    assert [r["status"] for r in rctx.step["substeps"]] == ["succeeded", "succeeded"]


def test_schema_validator_rejects_invented_fields_and_relative_urls():
    bad = {"@context": "https://schema.org", "@type": "WebPage", "name": "x", "url": "/relative", "rankingScore": 9}
    problems = sc.validate_block(bad)
    assert any("unknown field" in p for p in problems) and any("absolute" in p for p in problems)
    good = sc.web_page(name="Pune colleges", url=f"{SITE}/colleges-in-pune")
    assert sc.validate_block(good) == []
