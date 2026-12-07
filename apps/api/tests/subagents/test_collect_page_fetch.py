"""page_fetch: polite fetch with robots.txt, HTML kept in scratch, failures visible (never silently dropped)."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.platform.flow import FlowItem
from tests.fixtures.ops import PROVIDER
from tests.harness_helpers import agent_call, run_agent


async def test_page_fetch_records_status_and_keeps_html(tenant):
    items = [
        FlowItem(title="home", url=f"{PROVIDER}/"),
        FlowItem(title="missing", url=f"{PROVIDER}/nope"),
        FlowItem(title="private", url=f"{PROVIDER}/private/admin"),
        FlowItem(title="no url"),
        FlowItem(title="passthrough", url=f"{PROVIDER}/courses", data={"passthrough": True}),
    ]
    async with agent_call(tenant, "page_fetch", config={"max_pages": 10}) as call:
        out = await run_agent(call, items)
    home, missing, private, no_url, passthrough = out
    assert home.data["fetched"] is True and home.data["http_status"] == 200
    assert "Provider Colleges" in call.scratch["html"][f"{PROVIDER}/"] and call.scratch["status"][f"{PROVIDER}/"] == 200
    assert missing.data["fetched"] is False and missing.data["http_status"] == 404 and "fetch_failed" in missing.flags
    assert private.data["fetched"] is False and private.data["blocked_by_robots"] is True, "robots.txt disallows /private"
    assert f"{PROVIDER}/private/admin" not in call.scratch["html"]
    assert "fetched" not in no_url.data and "fetched" not in passthrough.data
    assert check_output(call.manifest, out) == []


async def test_page_fetch_stops_at_the_page_budget_and_says_so(tenant):
    items = [FlowItem(title=p, url=f"{PROVIDER}{p}") for p in ("/", "/courses", "/contact")]
    async with agent_call(tenant, "page_fetch", config={"max_pages": 2}) as call:
        out = await run_agent(call, items)
    assert [o.url for o in out] == [f"{PROVIDER}/", f"{PROVIDER}/courses"]
    assert any("max_pages" in log["message"] for log in call.rctx.logs)
