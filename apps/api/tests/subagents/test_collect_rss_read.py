"""rss_read: new feed entries de-duplicated by canonical URL (tracking parameters ignored), inputs passed through."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.platform.flow import FlowItem
from tests.fixtures.ops import PROVIDER
from tests.harness_helpers import agent_call, run_agent


async def test_rss_read_adds_new_entries_only(tenant):
    known = FlowItem(title="Already have it", url=f"{PROVIDER}/news/mba-scholarship")
    async with agent_call(tenant, "rss_read", config={"feeds": [f"{PROVIDER}/feed.xml"]}) as call:
        out = await run_agent(call, [known])
    assert out[0] is known
    new = out[1:]
    assert len(new) == 1 and new[0].url.startswith(f"{PROVIDER}/news/btech-calendar"), [i.url for i in new]
    assert new[0].data == {"source": "rss", "feed": f"{PROVIDER}/feed.xml"} and new[0].title.startswith("Admission calendar")
    assert check_output(call.manifest, out) == []


async def test_rss_read_without_feeds_does_nothing(tenant):
    item = FlowItem(title="x")
    async with agent_call(tenant, "rss_read", config={}) as call:
        out = await run_agent(call, [item])
    assert out == [item] and call.rctx.tool_calls == 0
