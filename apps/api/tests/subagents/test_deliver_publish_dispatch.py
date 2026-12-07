"""publish_dispatch: never publishes without a connection, never publishes failed/duplicate content, never acts in a
test run and pauses for approval before a real delivery."""

from __future__ import annotations

import pytest

from aentazo.harness.contracts import check_output
from aentazo.platform.flow import FlowItem
from aentazo.platform.runtime import AwaitingApproval
from tests.agents.ops_helpers import content_row, webhook_to_live
from tests.fixtures.ops import HOOK_INBOX
from tests.harness_helpers import agent_call, run_agent


async def test_without_a_connection_nothing_is_sent(tenant):
    cid = await content_row(tenant, title="Pune B.Tech guide", slug="pune-btech-guide-a")
    item = FlowItem(title="Pune B.Tech guide", content_id=cid)
    async with agent_call(tenant, "publish_dispatch", persist=True) as call:
        out = await run_agent(call, [item])
    pub = out[0].data["publication"]
    assert pub["live_url"] is None and pub["results"] == [] and "No publishing connection" in pub["note"]
    assert check_output(call.manifest, out) == []


async def test_failed_quality_is_never_published_and_test_runs_never_act(authed, tenant):
    conn = await webhook_to_live(authed)
    good = await content_row(tenant, title="Good guide", slug="good-guide")
    bad = await content_row(tenant, title="Bad guide", slug="bad-guide")
    items = [FlowItem(title="Good guide", content_id=good), FlowItem(title="Bad guide", content_id=bad, flags=["quality_failed"])]
    before = len(HOOK_INBOX)
    async with agent_call(tenant, "publish_dispatch", config={"connections": [conn]}, persist=False) as call:
        out = await run_agent(call, items)
    assert len(HOOK_INBOX) == before, "a test run never publishes"
    assert "not_published" in out[1].flags and "publication" not in out[1].data
    assert any("Test run" in n for n in call.notes)


async def test_a_real_delivery_waits_for_approval(authed, tenant):
    conn = await webhook_to_live(authed)
    cid = await content_row(tenant, title="Mumbai MBA guide", slug="mumbai-mba-guide")
    before = len(HOOK_INBOX)
    async with agent_call(tenant, "publish_dispatch", config={"connections": [conn]}, persist=True) as call:
        with pytest.raises(AwaitingApproval) as exc:
            await run_agent(call, [FlowItem(title="Mumbai MBA guide", content_id=cid)])
    assert "publish 1 item(s) to Client site" in str(exc.value)
    assert len(HOOK_INBOX) == before
