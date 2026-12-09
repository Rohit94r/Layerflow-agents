"""Web Researcher ("web_researcher"): web search through the server's SearXNG, then a clean reading list: search engines,
social sites, files and duplicates dropped, at most max_per_site pages per website."""

from __future__ import annotations

import pytest

from aentazo.agents.scraper.web_researcher import skip_reason
from aentazo.core.config import get_settings
from aentazo.harness.contracts import check_output
from aentazo.harness.registry import get_registry
from tests.agents.seo_team_helpers import run_team, team_context
from tests.fixtures.scraper_site import SEARX, SHOP


@pytest.fixture
def searx(monkeypatch):
    monkeypatch.setattr(get_settings(), "searxng_url", SEARX)
    yield


def test_skip_rules():
    assert skip_reason("https://www.facebook.com/x") and skip_reason("https://m.youtube.com/watch?v=1")
    assert skip_reason("https://www.google.co.in/search?q=x") and skip_reason("https://example.com/list.pdf")
    assert skip_reason("https://news.google.com/rss/articles/abc") is None, "News-only results are Google News links: kept"
    assert skip_reason("https://www.example-college.in/fees") is None


async def test_searches_the_web_and_keeps_only_readable_pages(tenant, searx):
    cfg = {"request": "scraper shop products", "search_queries": ["scraper shop products"], "search_engine": "web", "max_per_site": 5}
    async with team_context(tenant, "web_researcher", config=cfg, persist=True) as (rctx, config):
        out = await run_team(rctx, config)
    urls = [o.url for o in out]
    assert urls == [f"{SHOP}/product/1", f"{SHOP}/product/2"], urls
    assert all(o.data["source"] == "search" and o.data["site"] == "shop.scraper.example.com" for o in out)
    assert check_output(get_registry().get("web_researcher"), out) == []


async def test_one_website_cannot_crowd_out_the_rest_and_nothing_found_is_explained(tenant, searx):
    cfg = {"search_queries": ["scraper shop products"], "search_engine": "web", "max_per_site": 1}
    async with team_context(tenant, "web_researcher", config=cfg, persist=True) as (rctx, config):
        out = await run_team(rctx, config)
    assert [o.url for o in out] == [f"{SHOP}/product/1"]
    async with team_context(tenant, "web_researcher", config={}, persist=True) as (rctx, config):
        assert await run_team(rctx, config) == []
