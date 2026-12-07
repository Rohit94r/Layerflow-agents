"""sitemap_read: pages from robots.txt / sitemap.xml, same site, capped by max_pages, input items passed through."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.platform.flow import FlowItem
from tests.fixtures.ops import PROVIDER
from tests.harness_helpers import agent_call, run_agent


async def test_sitemap_read_lists_the_sites_pages(tenant):
    async with agent_call(tenant, "sitemap_read", config={"site_url": PROVIDER, "max_pages": 10}) as call:
        out = await run_agent(call, [FlowItem(title="input", url="https://elsewhere.example.com/x")])
    pages = [o for o in out if not o.data.get("passthrough")]
    assert [p.url for p in pages] == [f"{PROVIDER}/", f"{PROVIDER}/courses", f"{PROVIDER}/contact"]
    assert pages[0].data["discovered_via"] == "input" and {p.data["discovered_via"] for p in pages[1:]} == {"sitemap"}
    assert out[-1].url == "https://elsewhere.example.com/x" and out[-1].data["passthrough"] is True
    assert call.shared["sitemaps"] == [f"{PROVIDER}/sitemap.xml"] and call.shared["site_url"] == PROVIDER
    assert check_output(call.manifest, out) == []


async def test_sitemap_read_respects_the_page_budget(tenant):
    async with agent_call(tenant, "sitemap_read", config={"site_url": PROVIDER, "max_pages": 2}) as call:
        out = await run_agent(call, [])
    assert [o.url for o in out] == [f"{PROVIDER}/", f"{PROVIDER}/courses"]
    assert any("max_pages" in log["message"] for log in call.rctx.logs)
