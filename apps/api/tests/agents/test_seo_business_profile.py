"""Business Understanding (business_profile) as its team: sitemap_read → page_fetch → html_extract → @self. A product
site is recognised as one: city and course features are switched off (never "failed"), the subjects come from the site,
the profile is saved for the workspace and every agent prompt carries it."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.harness.registry import get_registry
from aentazo.platform.flow import FlowItem
from tests.agents.seo_team_helpers import run_team, team_context
from tests.fixtures.ops import PROVIDER, SAAS


async def test_a_product_site_is_not_city_based(tenant):
    async with team_context(tenant, "business_profile", config={"site_url": SAAS}, persist=True) as (rctx, cfg):
        out = await run_team(rctx, cfg, [FlowItem(title=SAAS, url=SAAS)])
    assert len(out) == 1 and check_output(get_registry().get("business_profile"), out) == []
    p = out[0].data["profile"]
    assert p["site_type"] == "saas" and p["local"] is False and p["cities"] == []
    assert p["features"]["city_pages"]["on"] is False and "not city-based" in p["features"]["city_pages"]["why"]
    assert p["features"]["topic_blogs"]["on"] is True and p["features"]["product_pages"]["on"] is True
    assert any("social media" in t for t in p["topics"]), p["topics"]
    assert p["summary"] and p["audience"]

    from aentazo.harness.tools import load_profile
    saved = await load_profile(tenant.id)
    assert saved and saved["site_type"] == "saas" and saved["updated_at"], "the profile is saved for the workspace"

    # Every agent's prompt now carries the business profile.
    async with team_context(tenant, "topic_finder") as (rctx2, cfg2):
        from aentazo.harness.context import AgentCall
        from aentazo.harness.budgets import Budget
        m = get_registry().get("topic_finder")
        call = AgentCall(rctx=rctx2, manifest=m, primary=m, config=cfg2, budget=Budget(limits={}, label="t"),
                         shared={}, scratch={}, path="1")
        prompt = await call.system_prompt()
    assert "BUSINESS PROFILE" in prompt and "Local business: no" in prompt


async def test_a_college_site_keeps_city_pages(tenant):
    async with team_context(tenant, "business_profile", config={"site_url": PROVIDER}) as (rctx, cfg):
        out = await run_team(rctx, cfg, [FlowItem(title=PROVIDER, url=PROVIDER)])
    p = out[0].data["profile"]
    assert p["site_type"] == "education" and p["local"] is True and set(p["cities"]) == {"pune", "mumbai", "nagpur"}
    assert p["features"]["city_pages"]["on"] and p["features"]["course_pages"]["on"]
