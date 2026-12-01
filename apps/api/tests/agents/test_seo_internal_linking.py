"""Internal Linking ("internal_linking") as its team (sitemap_read → page_fetch → @self) on the mocked site: orphan
pages are detected, a course hub that does not link down to a live city page is reported, and a new page gets an
anchor plan (its hub, a sibling city page, a related published article) with descriptive anchors only."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.harness.registry import get_registry
from aentazo.seo.linking import good_anchor
from aentazo.platform.flow import FlowItem
from tests.agents.seo_team_helpers import SITE, make_content, make_dataset, run_team, team_context

PLAN_ROWS = [
    {"cluster_id": "pune-btech", "primary_keyword": "best btech colleges in pune", "city": "pune", "course": "btech",
     "page_type": "listing", "target_url": f"{SITE}/btech-colleges-in-pune", "parent_url": f"{SITE}/btech-colleges", "needs_data": False},
    {"cluster_id": "mumbai-btech", "primary_keyword": "best btech colleges in mumbai", "city": "mumbai", "course": "btech",
     "page_type": "listing", "target_url": f"{SITE}/btech-colleges-in-mumbai", "parent_url": f"{SITE}/btech-colleges", "needs_data": False},
    {"cluster_id": "delhi-btech", "primary_keyword": "best btech colleges in delhi", "city": "delhi", "course": "btech",
     "page_type": "listing", "target_url": f"{SITE}/btech-colleges-in-delhi", "parent_url": f"{SITE}/btech-colleges", "needs_data": True},
]


async def page_plan(tenant) -> str:
    spec = next(d for d in get_registry().teams["seo"].datasets if d["slug"] == "seo-page-plan")
    return await make_dataset(tenant, "seo-page-plan", spec["key_field"], spec["fields"], PLAN_ROWS)


async def test_internal_linking_finds_orphans_and_hub_gaps(tenant):
    ds = await page_plan(tenant)
    async with team_context(tenant, "internal_linking", config={"page_plan_dataset": ds}) as (rctx, cfg):
        out = await run_team(rctx, cfg)
    by_url = {(o.url or o.data["url"]).rstrip("/"): o for o in out}
    assert by_url[f"{SITE}/btech-colleges-in-pune-copy"].data["orphan"] is True
    assert by_url[f"{SITE}/btech-colleges-in-mumbai"].data["orphan"] is True
    assert by_url[f"{SITE}/btech-colleges-in-pune"].data["orphan"] is False
    assert by_url[f"{SITE}/btech-colleges"].data["inbound_links"] >= 3
    hub_issues = by_url[f"{SITE}/btech-colleges"].data["link_issues"]
    assert any(i["issue"] == "hub_missing_link" and "btech-colleges-in-mumbai" in i["evidence"] for i in hub_issues)
    assert not any("btech-colleges-in-pune" in i["evidence"] for i in hub_issues), "the hub already links to the Pune page"
    assert by_url[f"{SITE}/btech-colleges-in-mumbai"].data["link_issues"] == [], "the Mumbai page links back to its hub"
    assert "orphan" in by_url[f"{SITE}/btech-colleges-in-mumbai"].flags
    assert check_output(get_registry().get("internal_linking"), out) == []
    assert "Orphan pages" in rctx.outputs["report"]


async def test_internal_linking_plans_descriptive_links_for_a_new_page(tenant):
    ds = await page_plan(tenant)
    await make_content(tenant, "Btech fees in Pune for the 2026 batch", "Fees at btech colleges in Pune went up this year.",
                       slug="btech-fees-in-pune-2026", seo={"canonical_url": f"{SITE}/blog/btech-fees-in-pune-2026"})
    new = FlowItem(title="Best btech colleges in Pune: 2026 guide",
                   data={"keyword": "best btech colleges in pune", "course": "btech", "city": "pune",
                         "target_url": f"{SITE}/blog/best-btech-colleges-in-pune", "parent_url": f"{SITE}/btech-colleges"})
    async with team_context(tenant, "internal_linking", config={"page_plan_dataset": ds, "max_pages": 10}) as (rctx, cfg):
        out = await run_team(rctx, cfg, [new])
    assert len(out) == 1, "a run with new pages returns those pages with their link plan"
    links = out[0].data["internal_links"]
    hrefs = {lk["href"] for lk in links}
    assert f"{SITE}/btech-colleges" in hrefs, "the new page links up to its course hub"
    assert f"{SITE}/btech-colleges-in-mumbai" in hrefs, "and across to a sibling city page with real data"
    assert f"{SITE}/btech-colleges-in-delhi" not in hrefs, "never to a page held back for missing data"
    assert f"{SITE}/blog/btech-fees-in-pune-2026" in hrefs, "and to a related published article"
    assert all(good_anchor(lk["anchor"]) and lk["reason"] for lk in links), "descriptive anchors only"
    assert out[0].data["orphan"] is False and out[0].data["link_from"] == [f"{SITE}/btech-colleges"]
    assert check_output(get_registry().get("internal_linking"), out) == []
    assert [r["key"] for r in rctx.step["substeps"]] == ["sitemap_read", "page_fetch", "internal_linking"]
