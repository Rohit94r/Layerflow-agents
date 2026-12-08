"""url_source: incoming pages win; otherwise start URLs, sitemap and dataset URLs, filtered, de-duplicated and capped (never silently)."""

from __future__ import annotations

from aentazo.platform.flow import FlowItem
from tests.agents.seo_team_helpers import make_dataset
from tests.fixtures.scraper_site import SHOP
from tests.harness_helpers import agent_call, run_agent


async def test_incoming_pages_win_over_settings(tenant):
    items = [FlowItem(title="x", url=f"{SHOP}/about")]
    async with agent_call(tenant, "url_source", config={"start_urls": [f"{SHOP}/"]}) as call:
        out = await run_agent(call, items)
    assert [i.url for i in out] == [f"{SHOP}/about"]


async def test_start_urls_sitemap_dataset_dedupe_filter_and_cap(tenant):
    ds = await make_dataset(tenant, "crawl", "url", [{"key": "url", "label": "U", "type": "url"}, {"key": "status", "label": "S", "type": "number"}],
                            [{"url": f"{SHOP}/product/9", "status": 200}, {"url": f"{SHOP}/broken", "status": 404}, {"url": f"{SHOP}/about", "status": 200}])
    cfg = {"start_urls": [f"{SHOP}/", "not-a-url"], "use_sitemap": True, "source_dataset": ds, "exclude_patterns": ["/product/2"], "max_pages": 50}
    async with agent_call(tenant, "url_source", config=cfg) as call:
        out = await run_agent(call, [])
    urls = [i.url for i in out]
    assert urls[0] == f"{SHOP}/" and urls.count(f"{SHOP}/about") == 1, "de-duplicated across sources"
    assert f"{SHOP}/product/2" not in urls and f"{SHOP}/broken" not in urls and f"{SHOP}/product/9" in urls
    assert any("not-a-url" in n for n in call.notes), "a bad URL is reported, not ignored"

    async with agent_call(tenant, "url_source", config={**cfg, "max_pages": 2}) as call:
        assert len(await run_agent(call, [])) == 2

    async with agent_call(tenant, "url_source", config={}) as call:
        assert await run_agent(call, []) == [] and any("No pages to read" in n for n in call.notes)
