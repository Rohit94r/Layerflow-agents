"""Competitor Content Watch ("competitor_watch"): feed + sitemap discovery, the first run is a baseline (topics only from recent
posts), later runs find only new posts, and every new post becomes a topic row for the SEO room."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.harness.registry import get_registry
from tests.agents.scraper_helpers import room_dataset
from tests.agents.seo_team_helpers import dataset_rows, run_team, team_context
from tests.fixtures import scraper_site
from tests.fixtures.scraper_site import RIVAL


async def _run(tenant, cfg):
    async with team_context(tenant, "competitor_watch", config=cfg, persist=True) as (rctx, config):
        return await run_team(rctx, config), rctx


async def test_baseline_then_new_posts_become_topics(tenant):
    scraper_site.reset()
    posts = await room_dataset(tenant, "scraper", "scraper-competitor-posts")
    topics = await room_dataset(tenant, "scraper", "scraper-competitor-topics")
    cfg = {"competitor_sites": [RIVAL], "posts_dataset": posts, "topics_dataset": topics, "topic_days": 30}

    out, rctx = await _run(tenant, cfg)
    assert out == [], "first run = baseline, nothing is reported as new"
    rows = {r["key"]: r for r in await dataset_rows(posts)}
    assert set(rows) == {f"{RIVAL}/blog/winter-admissions-guide", f"{RIVAL}/blog/scholarship-checklist", f"{RIVAL}/blog/old-sitemap-only-post"}
    assert rows[f"{RIVAL}/blog/old-sitemap-only-post"]["title_source"] == "page" and rows[f"{RIVAL}/blog/old-sitemap-only-post"]["source"] == "sitemap"
    assert rows[f"{RIVAL}/blog/scholarship-checklist"]["competitor"] == "blog.rival.example.com"
    assert not any("/pricing" in k or "/about" in k for k in rows), "only post-like URLs from the sitemap"
    t = {r["key"] for r in await dataset_rows(topics)}
    assert "scholarship checklist for 2027" in t and "winter admissions guide" in t, "the brand suffix is dropped from the topic"

    out, _ = await _run(tenant, cfg)
    assert out == [], "nothing new on the second run"

    scraper_site.STATE["extra_post"] = True
    out, _ = await _run(tenant, cfg)
    assert [o.url for o in out] == [f"{RIVAL}/blog/hostel-fees"]
    assert out[0].data["topic"] == "hostel fees explained" and out[0].source_name == "blog.rival.example.com"
    assert check_output(get_registry().get("competitor_watch"), out) == []
    assert "hostel fees explained" in {r["key"] for r in await dataset_rows(topics)}
    scraper_site.reset()


async def test_baseline_topics_only_from_recent_posts_and_no_sites_is_not_a_crash(tenant):
    scraper_site.reset()
    topics = await room_dataset(tenant, "scraper", "scraper-competitor-topics")
    posts = await room_dataset(tenant, "scraper", "scraper-competitor-posts")
    await _run(tenant, {"competitor_sites": [RIVAL], "posts_dataset": posts, "topics_dataset": topics, "topic_days": 1})
    assert await dataset_rows(topics) == [], "the posts are older than topic_days"
    out, rctx = await _run(tenant, {})
    assert out == []
