"""team_notify: one message per hot lead (by default) to each notification connection, after approval."""

from __future__ import annotations

import json

import pytest

from aentazo.harness.contracts import check_output
from aentazo.platform.flow import FlowItem
from aentazo.platform.runtime import AwaitingApproval
from tests.agents.ops_helpers import slack_connection
from tests.harness_helpers import agent_call, run_agent
from tests.web_fixtures import SENT


def leads() -> list[FlowItem]:
    return [FlowItem(title="Riya", data={"name": "Riya", "category": "hot", "score": 90, "owner": "pune-desk@college.example",
                                         "reason": "Hot lead: ready within two weeks.", "source_url": "https://form.example/apply"}),
            FlowItem(title="Warm", data={"name": "Warm", "category": "warm", "score": 50})]


async def test_without_connections_nobody_is_notified(tenant):
    async with agent_call(tenant, "team_notify", persist=True) as call:
        out = await run_agent(call, leads())
    assert "notified" not in out[0].data and any("No notification connection" in n for n in call.notes)


async def test_notification_waits_for_approval_then_announces_hot_leads(authed, tenant):
    conn = await slack_connection(authed)
    before = len(SENT)
    async with agent_call(tenant, "team_notify", config={"notify_connections": [conn]}, persist=True) as call:
        with pytest.raises(AwaitingApproval):
            await run_agent(call, leads())
    assert len(SENT) == before

    async with agent_call(tenant, "team_notify", config={"notify_connections": [conn]}, persist=True, step={"approved": True}) as call:
        out = await run_agent(call, leads())
    assert len(SENT) == before + 1, "only the hot lead is announced by default"
    text = json.loads(SENT[-1].content)["text"]
    assert "HOT lead (90/100): Riya" in text and "pune-desk@college.example" in text
    assert out[0].data["notified"] == [{"connection_id": conn, "ok": True, "error": None}] and "notified" not in out[1].data
    assert check_output(call.manifest, out) == []
