"""Keyword & Locale Engine ("keyword_locale") as its whole team (keyword_expand → intent_classify → competitor_terms
(off) → @self): 10 cities × 4 templates × 1 course → exactly 40 keywords, one URL per cluster, zero duplicate
cluster_id, and the doorway-page guard holds back exactly the cities whose local data has fewer than 2 real fields."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.harness.registry import get_registry
from tests.agents.seo_team_helpers import SITE, dataset_rows, make_colleges, make_dataset, run_team, team_context

CITIES = ["pune", "mumbai", "delhi", "bangalore", "hyderabad", "chennai", "kolkata", "jaipur", "lucknow", "indore"]
TEMPLATES = ["best {course} colleges in {city}", "top {course} colleges in {city}", "{course} fees in {city}",
             "{course} admission in {city}"]


def spec(slug: str) -> dict:
    return next(d for d in get_registry().teams["seo"].datasets if d["slug"] == slug)


async def _datasets(tenant) -> tuple[str, str, str]:
    colleges = await make_colleges(tenant)
    kmap = await make_dataset(tenant, "seo-keyword-map", spec("seo-keyword-map")["key_field"], spec("seo-keyword-map")["fields"], [])
    plan = await make_dataset(tenant, "seo-page-plan", spec("seo-page-plan")["key_field"], spec("seo-page-plan")["fields"], [])
    return colleges, kmap, plan


async def test_keyword_locale_matrix_one_url_per_cluster_and_doorway_guard(tenant):
    colleges, kmap, plan = await _datasets(tenant)
    cfg = {"seed_templates": TEMPLATES, "cities": CITIES, "courses": ["btech"], "modifiers": [], "local_dataset": colleges,
           "keyword_map_dataset": kmap, "page_plan_dataset": plan, "site_url": SITE, "max_pages_per_run": 10}
    async with team_context(tenant, "keyword_locale", config=cfg, persist=True) as (rctx, c):
        out = await run_team(rctx, c)

    keywords = await dataset_rows(kmap)
    pages = await dataset_rows(plan)
    assert len(keywords) == 40 and len({k["key"] for k in keywords}) == 40
    assert len(pages) == 10 and len({p["key"] for p in pages}) == 10, "zero duplicate cluster_id"
    assert len({p["target_url"] for p in pages}) == 10, "one URL per cluster"
    for city in CITIES:
        mine = [k for k in keywords if k["city"] == city]
        assert len(mine) == 4 and len({k["cluster_id"] for k in mine}) == 1, city
        assert {k["target_url"] for k in mine} == {f"{SITE}/btech-colleges-in-{city}"}

    held = {p["city"] for p in pages if p["needs_data"]}
    assert held == set(CITIES) - {"pune", "mumbai"}, "needs_data exactly where the dataset lacks 2 real local fields"
    delhi = next(p for p in pages if p["city"] == "delhi")
    assert delhi["local_fields"] == ["fees_total"] and "placement_rate" in delhi["missing_fields"]
    assert next(p for p in pages if p["city"] == "bangalore")["local_fields"] == [], "an MBA-only college does not count for B.Tech"

    assert {o.data["city"] for o in out} == {"pune", "mumbai"}
    assert all(o.data["needs_data"] is False for o in out) and len({o.data["cluster_id"] for o in out}) == len(out)
    pune = next(o for o in out if o.data["city"] == "pune")
    assert pune.data["target_url"] == pune.data["canonical"] == f"{SITE}/btech-colleges-in-pune", "self-canonical"
    assert pune.data["parent_url"] == f"{SITE}/btech-colleges", "the course hub links down to the city page"
    assert {"fees_total", "placement_rate", "nirf_rank", "courses"} <= set(pune.data["local_fields"])
    assert pune.data["local_data"]["name"] == "Alpha Institute"
    assert check_output(get_registry().get("keyword_locale"), out) == []

    rows = rctx.step["substeps"]
    assert [r["key"] for r in rows] == ["local_facts", "keyword_expand", "intent_classify", "competitor_terms", "keyword_locale"]
    assert [r["status"] for r in rows] == ["succeeded", "succeeded", "succeeded", "off", "succeeded"]
    assert "2 ready to build" in rctx.outputs["report"] and "8 waiting for local data" in rctx.outputs["report"]


async def test_keyword_locale_without_local_data_plans_no_page(tenant):
    cfg = {"seed_templates": ["best {course} colleges in {city}"], "cities": ["pune", "delhi"], "courses": ["mba"], "site_url": SITE}
    async with team_context(tenant, "keyword_locale", config=cfg) as (rctx, c):
        out = await run_team(rctx, c)
    assert out == [], "no doorway pages: nothing is planned without real local data"
    assert "No page has enough local data yet" in (rctx.step["substeps"][-1]["note"] or "")


async def test_keyword_locale_skips_city_planning_for_a_business_that_is_not_city_based(tenant):
    """A product site has no cities or courses: the step does not fail, it says why and plans nothing, so the Topic
    Finder plans blogs from the business's own subjects."""
    async with team_context(tenant, "keyword_locale", config={"site_url": SITE}) as (rctx, cfg):
        out = await run_team(rctx, cfg)
    assert out == []
    assert "city pages are skipped" in (rctx.outputs.get("report") or "")
