"""Content Refresher ("content_refresher"): rules pick the articles (age, quality below the workspace threshold, missing SEO block or image,
thin text, audit issues, Search Console opportunities); the model only writes the plan, and a plan that breaks the SEO rules is never
kept. No published article → nothing to refresh."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.harness.registry import get_registry
from aentazo.services.seo_rules import validate_meta, validate_title_tag
from tests.agents.growth_helpers import article, seo_dataset
from tests.agents.seo_team_helpers import SITE
from tests.harness_helpers import agent_call, run_agent

OLD_BODY = "## Fees\nBTech fees in Pune vary by college. Students compare fees and placements before applying.\n\n## Placements\nPlacements matter."
GOOD_SEO = {"title_tag": "BTech admissions in Pune: the full process", "json_ld": [{"@type": "Article"}],
            "meta_description": "How BTech admission in Pune works in 2026: entrance exams, counselling rounds, documents and the dates each "
                                "college publishes for new students."}


async def test_refresher_picks_old_weak_articles_and_writes_plans_inside_the_rules(tenant):
    old_url = f"{SITE}/blog/btech-fees-pune"
    old = await article(tenant, "BTech fees in Pune", OLD_BODY, slug="btech-fees-pune", days_old=200, quality={"score": 60}, url=old_url)
    await article(tenant, "BTech admissions in Pune", "Admissions explained. " * 400, slug="btech-admissions-pune", days_old=3,
                  quality={"score": 95}, seo=GOOD_SEO, images=[{"url": f"{SITE}/a.jpg", "alt": "Campus"}], url=f"{SITE}/blog/btech-admissions-pune")
    await article(tenant, "Draft not live", OLD_BODY, slug="draft-not-live", status="draft", days_old=300)
    audit = await seo_dataset(tenant, "seo-audit", [{"url": old_url, "status": 200, "issues": ["missing_alt", "missing_meta"], "severity": "major"}])
    gsc = await seo_dataset(tenant, "seo-gsc-opportunities", [{"key": "q1", "query": "btech fees pune", "page": old_url, "opportunity": "low_ctr",
                                                                 "action": "Rewrite the title to win more clicks", "clicks": 2, "impressions": 900}])
    async with agent_call(tenant, "content_refresher", config={"audit_dataset": audit, "gsc_dataset": gsc}) as call:
        out = await run_agent(call)
    assert [o.data["content_id"] for o in out] == [old], "only the old, weak, published article needs a refresh"
    d = out[0].data
    text = " ".join(d["reasons"])
    assert "200 days ago" in text and "below your auto-publish threshold 75" in text and "No image" in text
    assert "Site audit" in text and "Search Console" in text
    assert {e["record"] for e in d["evidence"]} >= {f"content:{old}", f"seo-audit:{old_url}", "seo-gsc-opportunities:q1"}
    assert d["plan_source"] == "model" and d["priority"] == 100
    assert validate_title_tag(d["plan"]["title_tag"], h1=d["title"]) == [] and validate_meta(d["plan"]["meta_description"]) == []
    assert any(s["heading"] == "Fees" and s["action"] == "update" for s in d["plan"]["sections"])
    report = call.rctx.outputs["report"]
    assert "BTech fees in Pune" in report and "guarantee" not in report.lower()
    assert check_output(get_registry().get("content_refresher"), out) == []


async def test_rules_plan_without_the_model_and_nothing_to_refresh(tenant):
    async with agent_call(tenant, "content_refresher") as call:
        assert await run_agent(call) == []
    assert "No published article needs a refresh" in call.rctx.outputs["report"]

    cid = await article(tenant, "BTech fees in Pune", OLD_BODY, slug="btech-fees-pune", days_old=120)
    async with agent_call(tenant, "content_refresher", config={"write_plans": False}) as call:
        out = await run_agent(call)
    assert out[0].data["content_id"] == cid and out[0].data["plan_source"] == "rules"
    assert check_output(get_registry().get("content_refresher"), out) == []
