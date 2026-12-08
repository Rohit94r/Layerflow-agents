"""url_collect: start pages + their links (same site), news searches, searches per input item; deduped and capped."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.platform.flow import FlowItem
from tests.fixtures.ops import LEADS
from tests.harness_helpers import agent_call, run_agent


async def test_url_collect_start_page_and_links(tenant):
    async with agent_call(tenant, "url_collect", config={"start_urls": [f"{LEADS}/directory"], "max_urls": 30}) as call:
        out = await run_agent(call, [])
    urls = [o.url for o in out]
    assert urls[0] == f"{LEADS}/directory" and out[0].data["source"] == "start"
    assert {f"{LEADS}/org/alpha", f"{LEADS}/org/beta"} <= set(urls)
    assert all(o.data["source"] in ("start", "links") for o in out) and len(urls) == len(set(urls))
    assert f"{LEADS}/directory" in call.scratch["html"], "the start page HTML is reused by page_fetch"
    assert check_output(call.manifest, out) == []


async def test_url_collect_searches_for_each_plan_item(tenant):
    plan = FlowItem(title="coaching pune leadsfixture", data={"keyword": "coaching pune leadsfixture", "cluster_id": "pune-coaching"})
    async with agent_call(tenant, "url_collect", config={"search_from_items": True, "max_urls": 10}) as call:
        out = await run_agent(call, [plan])
    assert out[0] is plan and plan.data["plan_item"] is True
    found = out[1:]
    assert [o.url for o in found] == [f"{LEADS}/org/alpha", f"{LEADS}/org/beta"]
    assert all(o.data["source"] == "search" and o.data["for_cluster"] == "pune-coaching" for o in found)
    assert check_output(call.manifest, out) == []


async def test_url_collect_respects_max_urls(tenant):
    async with agent_call(tenant, "url_collect", config={"start_urls": [f"{LEADS}/directory"], "max_urls": 2}) as call:
        out = await run_agent(call, [])
    assert len(out) == 2 and any("max_urls" in log["message"] for log in call.rctx.logs)


async def test_url_collect_widens_to_a_year_when_there_is_no_recent_news(tenant):
    plan = FlowItem(title="study tips evergreenfixture", data={"keyword": "study tips evergreenfixture", "cluster_id": "tips"})
    async with agent_call(tenant, "url_collect", config={"search_from_items": True, "max_urls": 10}) as call:
        out = await run_agent(call, [plan])
    assert len(out) > 1, "an evergreen topic still gets sources"
    assert any("last year" in log["message"] for log in call.rctx.logs)
    async with agent_call(tenant, "url_collect", config={"search_from_items": True, "widen_search": False}) as call:
        assert await run_agent(call, [plan]) == [plan], "switched off: only this month's news"
