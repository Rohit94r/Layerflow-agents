"""html_extract: clean text, title, H1 and word count from a page (scratch HTML or fetched); failed pages untouched."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.platform.flow import FlowItem
from tests.fixtures.ops import PROVIDER, PROVIDER_CONTACT
from tests.harness_helpers import agent_call, run_agent


async def test_html_extract_reads_fetched_and_cached_pages(tenant):
    items = [
        FlowItem(title=f"{PROVIDER}/courses", url=f"{PROVIDER}/courses"),
        FlowItem(title=f"{PROVIDER}/contact", url=f"{PROVIDER}/contact", data={"fetched": True}),
        FlowItem(title="failed", url=f"{PROVIDER}/gone", data={"fetched": False}),
    ]
    async with agent_call(tenant, "html_extract") as call:
        call.scratch["html"] = {f"{PROVIDER}/contact": PROVIDER_CONTACT}
        out = await run_agent(call, items)
    courses, contact, failed = out
    assert courses.data["h1"] == "Programmes we guide students into"
    assert courses.data["word_count"] > 0 and "B.Tech" in courses.text
    assert courses.title and (courses.title == courses.url or "Courses" in courses.title)
    assert contact.data["h1"] == "Contact us"
    assert failed.title == "failed" and "word_count" not in failed.data and failed.text == ""
    assert call.rctx.tool_calls >= 1
    assert check_output(call.manifest, out) == []
