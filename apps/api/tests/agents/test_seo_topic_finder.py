"""Topic / Blog Finder ("topic_finder") as its whole team (rss_read → url_collect → html_extract → topic_rank → @self):
one topic per planned page, each with at least one live source URL; a source that duplicates published content is
dropped, and a planned page without a usable live source gets no topic (nothing is invented)."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.harness.registry import get_registry
from aentazo.platform.flow import FlowItem
from tests.agents.seo_team_helpers import SITE, make_content, run_team, team_context
from tests.fixtures.seo_site import TOPICS


def plan_item(keyword: str, keywords: list[str], city: str, course: str) -> FlowItem:
    return FlowItem(title=keyword, data={"plan_item": True, "keyword": keyword, "keywords": keywords, "city": city, "course": course,
                                         "cluster_id": f"{city}-{course}", "target_url": f"{SITE}/{course}-colleges-in-{city}",
                                         "canonical": f"{SITE}/{course}-colleges-in-{city}", "page_type": "listing"})


async def test_topic_finder_every_topic_has_live_sources_and_skips_published(tenant):
    published = await make_content(tenant, "MBA fees in Mumbai rise for 2026 batch", "MBA fees rose at business schools in Mumbai.",
                                   slug="mba-fees-in-mumbai-rise-for-2026-batch")
    plans = [plan_item("best btech colleges in pune", ["best btech colleges in pune", "btech fees in pune"], "pune", "btech"),
             plan_item("mba fees in mumbai", ["mba fees in mumbai"], "mumbai", "mba")]
    cfg = {"feeds": [f"{TOPICS}/feed.xml"], "search_from_items": False, "min_fit": 0.5}
    async with team_context(tenant, "topic_finder", config=cfg) as (rctx, c):
        out = await run_team(rctx, c, plans)

    assert len(out) == 1, "the Mumbai page's only source duplicates published content, so it gets no topic"
    topic = out[0]
    assert topic.data["cluster_id"] == "pune-btech" and topic.data["keyword"] == "best btech colleges in pune"
    urls = [s["url"] for s in topic.data["sources"]]
    assert urls and all(u.startswith(f"{TOPICS}/pune-") for u in urls), "every topic has live source URLs"
    assert topic.url == urls[0] and "Pune" in topic.text
    assert all(f"{TOPICS}/mumbai-mba-fees" not in [s["url"] for s in t.data["sources"]] for t in out)
    assert topic.data["target_url"] == f"{SITE}/btech-colleges-in-pune", "the plan data travels with the topic"
    assert check_output(get_registry().get("topic_finder"), out) == []

    rows = rctx.step["substeps"]
    assert [r["key"] for r in rows] == ["gsc_insights", "topic_ideas", "rss_read", "url_collect", "html_extract", "topic_rank", "topic_finder"]
    assert all(r["status"] == "succeeded" for r in rows)
    assert published


async def test_topic_finder_skips_a_topic_already_published_under_its_slug(tenant):
    await make_content(tenant, "Best btech colleges in Pune", "An earlier article on the same page topic.", slug="best-btech-colleges-in-pune")
    plans = [plan_item("best btech colleges in pune", ["best btech colleges in pune", "btech fees in pune"], "pune", "btech")]
    async with team_context(tenant, "topic_finder", config={"feeds": [f"{TOPICS}/feed.xml"], "search_from_items": False}) as (rctx, c):
        out = await run_team(rctx, c, plans)
    assert out == [], "a topic whose slug is already published is not written again"


async def test_a_slow_model_never_stalls_topic_ideas(tenant, monkeypatch):
    """The model answers too slowly (a busy CPU server): topic ideas fall back to the site's own page titles within the
    model time limit, and the Topic Finder still finishes."""
    import asyncio

    from aentazo.harness import context as ctx_mod
    from aentazo.subagents.plan import topic_ideas

    monkeypatch.setattr(topic_ideas, "MODEL_TIMEOUT_S", 1)
    real = ctx_mod.AgentCall.model

    async def slow(self, **kw):
        if kw.get("task") == "seoc_topic_ideas":
            await asyncio.sleep(3600)
        return await real(self, **kw)

    monkeypatch.setattr(ctx_mod.AgentCall, "model", slow)
    async with team_context(tenant, "topic_finder") as (rctx, cfg):
        await asyncio.wait_for(run_team(rctx, cfg), timeout=60)
    ideas = next(s for s in rctx.step["substeps"] if s["key"] == "topic_ideas")
    assert ideas["status"] == "succeeded", ideas
    assert ideas["duration_ms"] < 30000
    logs = [str(l.get("message") or "") for l in rctx.logs or []]
    assert any("page titles instead of the model" in m and "did not answer within 1s" in m for m in logs), logs
    assert any("new topic idea(s) from your website (site)" in m for m in logs), logs


def test_a_web_source_must_fit_the_topic_by_its_own_words():
    """Whole-web results for a brand query can be another company with a similar name: they count only when their own
    words fit the topic (news results found for the keyword keep counting as before)."""
    from aentazo.agents.seo.topic_finder import matches

    plan = FlowItem(title="acme ai tools pricing", data={"plan_item": True, "keyword": "acme ai tools pricing",
                                                         "keywords": ["acme ai tools pricing"]})
    other = FlowItem(title="Acme3D Print Cost Calculator", url="https://acme3d.example.com", text="Free 3D print cost calculator.",
                     data={"for_keyword": "acme ai tools pricing", "web": True})
    right = FlowItem(title="Acme AI tools pricing explained", url="https://blog.example.com/acme",
                     text="Acme pricing for AI tools: plans and per-seat costs.", data={"for_keyword": "acme ai tools pricing", "web": True})
    news = FlowItem(title="Something else", url="https://news.example.com/x", data={"for_keyword": "acme ai tools pricing"})
    assert matches(plan, other) < 0.3 <= matches(plan, right)
    from aentazo.agents.seo.topic_finder import brand_tokens
    brand = brand_tokens("www.acme.com")
    assert brand == {"acme"}
    lookalike = FlowItem(title="Acme3D tools for 3D printing", url="https://acme3d.example.com", text="Acme 3D printing tools catalogue.",
                         data={"for_keyword": "acme ai tools pricing", "web": True})
    assert matches(plan, lookalike, brand) == 0.0, "the brand name alone does not make a page fit"
    assert matches(plan, right, brand) >= 0.5
    assert matches(plan, news) == 1.0
