"""change_notify: one message per changed page after approval; baselines and unchanged pages are never announced."""

from __future__ import annotations

import json

import pytest

from aentazo.harness.contracts import check_output
from aentazo.platform.flow import FlowItem
from aentazo.platform.runtime import AwaitingApproval
from tests.agents.ops_helpers import slack_connection
from tests.harness_helpers import agent_call, run_agent
from tests.web_fixtures import SENT


def pages() -> list[FlowItem]:
    change = {"summary": "Price changed: INR 1999 → INR 1499", "old_value": "INR 1999", "new_value": "INR 1499"}
    return [FlowItem(title="Product 1", url="https://shop.example/p1", data={"url": "https://shop.example/p1", "changed": True, "baseline": False, "change": change}),
            FlowItem(title="Product 2", url="https://shop.example/p2", data={"url": "https://shop.example/p2", "changed": False, "baseline": True})]


async def test_without_connections_nobody_is_notified(tenant):
    async with agent_call(tenant, "change_notify", persist=True) as call:
        out = await run_agent(call, pages())
    assert "notified" not in out[0].data and any("No notification connection" in n for n in call.notes)


async def test_waits_for_approval_then_announces_only_changes(authed, tenant):
    conn = await slack_connection(authed)
    before = len(SENT)
    async with agent_call(tenant, "change_notify", config={"notify_connections": [conn]}, persist=True) as call:
        with pytest.raises(AwaitingApproval):
            await run_agent(call, pages())
    assert len(SENT) == before
    async with agent_call(tenant, "change_notify", config={"notify_connections": [conn]}, persist=True, step={"approved": True}) as call:
        out = await run_agent(call, pages())
    assert len(SENT) == before + 1
    text = json.loads(SENT[-1].content)["text"]
    assert "Product 1" in text and "INR 1499" in text and "https://shop.example/p1" in text
    assert out[0].data["notified"][0]["ok"] and "notified" not in out[1].data
    assert check_output(call.manifest, out) == []
