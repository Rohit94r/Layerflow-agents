"""Deep Crawler ("deep_crawler") on the mocked shop: breadth-first by depth, robots.txt respected, same site only, pagination followed,
patterns and budgets honoured, one record per page tried (also the failed ones)."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.harness.registry import get_registry
from tests.agents.scraper_helpers import room_dataset
from tests.agents.seo_team_helpers import dataset_rows, run_team, team_context
from tests.fixtures.scraper_site import SHOP


async def test_crawls_breadth_first_with_robots_pagination_and_records(tenant):
    ds = await room_dataset(tenant, "scraper", "scraper-crawl-pages")
    cfg = {"start_urls": [f"{SHOP}/"], "max_depth": 2, "max_pages": 50, "crawl_dataset": ds}
    async with team_context(tenant, "deep_crawler", config=cfg, persist=True) as (rctx, config):
        out = await run_team(rctx, config)
    urls = {o.url for o in out}
    assert urls == {f"{SHOP}/", f"{SHOP}/products", f"{SHOP}/about", f"{SHOP}/product/1", f"{SHOP}/product/2",
                    f"{SHOP}/products?page=2", f"{SHOP}/product/3", f"{SHOP}/product/4"}
    assert not any("/private" in u or "other.example.org" in u for u in urls), "robots.txt and same_site are enforced"
    by = {o.url: o.data for o in out}
    assert by[f"{SHOP}/"]["depth"] == 0 and by[f"{SHOP}/products"]["depth"] == 1 and by[f"{SHOP}/product/1"]["depth"] == 2
    assert by[f"{SHOP}/products?page=2"]["depth"] == 1, "pagination stays at the depth of the list"
    assert by[f"{SHOP}/products"]["title"] == "Products | Scraper Shop" and by[f"{SHOP}/products"]["h1"] == "Products"
    assert by[f"{SHOP}/products"]["found_on"] == f"{SHOP}/" and by[f"{SHOP}/"]["fingerprint"]
    assert check_output(get_registry().get("deep_crawler"), out) == []

    rows = {r["key"]: r for r in await dataset_rows(ds)}
    assert f"{SHOP}/private/admin" in rows and rows[f"{SHOP}/private/admin"]["error"] == "blocked by robots.txt"
    assert set(urls) <= set(rows)
    assert "blocked by robots.txt" in rctx.outputs["report"]


async def test_depth_page_and_pattern_limits(tenant):
    async with team_context(tenant, "deep_crawler", config={"start_urls": [f"{SHOP}/"], "max_depth": 0}) as (rctx, config):
        out = await run_team(rctx, config)
    assert [o.url for o in out] == [f"{SHOP}/"]

    async with team_context(tenant, "deep_crawler", config={"start_urls": [f"{SHOP}/"], "max_depth": 3, "max_pages": 3}) as (rctx, config):
        out = await run_team(rctx, config)
    assert len(out) == 3, "max_pages stops the crawl"

    cfg = {"start_urls": [f"{SHOP}/"], "max_depth": 3, "include_patterns": ["/product*"], "exclude_patterns": ["/product/4"]}
    async with team_context(tenant, "deep_crawler", config=cfg) as (rctx, config):
        out = await run_team(rctx, config)
    urls = {o.url for o in out}
    assert f"{SHOP}/about" not in urls and f"{SHOP}/product/4" not in urls and f"{SHOP}/product/3" in urls


async def test_sitemap_seeds_and_nothing_to_crawl(tenant):
    cfg = {"use_sitemap": True, "site_url": SHOP, "max_depth": 0, "max_pages": 10}
    async with team_context(tenant, "deep_crawler", config=cfg) as (rctx, config):
        out = await run_team(rctx, config)
    assert {o.url for o in out} == {f"{SHOP}/", f"{SHOP}/products", f"{SHOP}/product/1", f"{SHOP}/product/2", f"{SHOP}/about",
                                    f"{SHOP}/products?page=2"}
    assert sum(o.data["found_on"] == "sitemap" for o in out) == 5, "pagination is followed even at depth 0"

    async with team_context(tenant, "deep_crawler", config={}) as (rctx, config):
        assert await run_team(rctx, config) == []
