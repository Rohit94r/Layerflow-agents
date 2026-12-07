"""Client Onboarding (onboarding) as its team: sitemap_read → page_fetch → html_extract → @self. The proposal holds only
what the website shows, and every value carries the page it was found on."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.harness.registry import get_registry
from aentazo.seo.cities import display_name
from aentazo.platform.flow import FlowItem
from tests.agents.seo_team_helpers import run_team, team_context
from tests.fixtures.ops import PROVIDER, PROVIDER_CONTACT, PROVIDER_COURSES, PROVIDER_HOME


async def test_onboarding_proposes_only_what_the_site_shows(tenant):
    async with team_context(tenant, "onboarding", config={"site_url": PROVIDER, "max_pages": 10}) as (rctx, config):
        out = await run_team(rctx, config, [FlowItem(title=PROVIDER, url=PROVIDER)])
    assert len(out) == 1
    p = out[0].data["proposal"]
    assert p["website"] == PROVIDER and p["domain"] == "provider.example.com" and p["brand_name"] == "Provider Colleges"
    assert set(p["cities"]) == {"pune", "mumbai", "nagpur"}
    assert p["courses"] == ["btech", "mba"]
    assert p["feeds"] == [f"{PROVIDER}/feed.xml"] and p["sitemaps"] == [f"{PROVIDER}/sitemap.xml"]
    assert p["platform"] == "wordpress" and p["suggested_connections"] == ["wordpress"]
    assert {"fees_total", "placement_rate", "entrance_exams"} <= set(p["dataset_fields"])
    assert p["seed_templates"] and all("{course}" in t and "{city}" in t for t in p["seed_templates"])
    assert p["pages_read"] == 3 and p["brand_voice"] and p["brand_voice"] != "not enough text"

    # No fictional values: every city really appears on the site, and every proposed value has evidence.
    site_text = (PROVIDER_HOME + PROVIDER_COURSES + PROVIDER_CONTACT).lower()
    assert all(display_name(c).lower() in site_text for c in p["cities"])
    by_field: dict[str, list[dict]] = {}
    for e in p["evidence"]:
        by_field.setdefault(e["field"], []).append(e)
        assert e["found_on"].startswith(PROVIDER) and e["value"]
    for field in ("cities", "courses", "feeds", "sitemaps", "dataset_fields"):
        assert len(by_field.get(field, [])) == len(p[field]), field
    for field in ("brand_name", "platform", "brand_voice", "seed_templates"):
        assert by_field.get(field), field
    assert [s["status"] for s in rctx.step["substeps"]] == ["succeeded"] * 4
    assert check_output(get_registry().get("onboarding"), out) == []
