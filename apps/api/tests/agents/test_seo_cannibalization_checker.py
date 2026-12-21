"""Keyword Cannibalization Checker ("cannibalization_checker"): pages that target the same search are grouped with the records they come
from and one fix (merge when both are live and near-identical, re-target an article that is not live yet); unrelated pages are left
alone, and an empty workspace gives no conflict."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.harness.registry import get_registry
from tests.agents.growth_helpers import article, seo_dataset
from tests.agents.seo_team_helpers import SITE
from tests.harness_helpers import agent_call, run_agent


async def test_competing_pages_are_grouped_with_evidence_and_a_fix(tenant):
    strong = await article(tenant, "Best BTech colleges in Pune", "Body.", slug="best-btech-colleges-pune", days_old=60,
                           seo={"primary_keyword": "best btech colleges in pune"}, quality={"score": 92}, url=f"{SITE}/blog/best-btech-colleges-pune")
    weak = await article(tenant, "Top BTech colleges, Pune", "Body.", slug="top-btech-colleges-pune", days_old=10,
                         seo={"primary_keyword": "btech colleges in pune best"}, quality={"score": 70}, url=f"{SITE}/blog/top-btech-colleges-pune")
    draft = await article(tenant, "BTech fees in Mumbai", "Body.", slug="btech-fees-mumbai-guide", status="draft",
                          seo={"keywords": ["btech fees mumbai"]})
    await article(tenant, "Hostel life tips for first years", "Body.", slug="hostel-life", seo={"primary_keyword": "hostel life tips"})
    kmap = await seo_dataset(tenant, "seo-keyword-map", [{"keyword": "btech fees mumbai", "target_url": f"{SITE}/btech-fees-in-mumbai"}])
    async with agent_call(tenant, "cannibalization_checker", config={"keyword_map_dataset": kmap}) as call:
        out = await run_agent(call)
    assert len(out) == 2, [o.title for o in out]
    merge = next(o.data for o in out if o.data["action"] == "merge")
    assert merge["keep"] == f"content:{strong}" and {p["record"] for p in merge["pages"]} == {f"content:{strong}", f"content:{weak}"}
    assert "301" in merge["recommendation"] and merge["similarity"] == 1.0
    retarget = next(o.data for o in out if o.data["action"] == "retarget")
    assert {p["record"] for p in retarget["pages"]} == {f"content:{draft}", "seo-keyword-map:btech fees mumbai"}
    assert "BTech fees in Mumbai" in retarget["recommendation"] and "different keyword" in retarget["recommendation"]
    assert all(len(o.data["evidence"]) >= 2 for o in out)
    assert "2 conflict(s)" in call.rctx.outputs["report"]
    assert check_output(get_registry().get("cannibalization_checker"), out) == []


async def test_nothing_to_compare_gives_no_conflict(tenant):
    async with agent_call(tenant, "cannibalization_checker") as call:
        assert await run_agent(call) == []
    assert "Nothing to compare yet" in call.rctx.outputs["report"]
