"""followup_send: fixed-wording follow-ups, always with an opt-out line; sent only after approval and with an email connection."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.platform.flow import FlowItem
from aentazo.leads.outreach import Sender
from aentazo.subagents.deliver.followup_send import compose
from tests.agents.outreach_helpers import SENDER, lead, outreach_datasets
from tests.agents.seo_team_helpers import dataset_rows
from tests.harness_helpers import agent_call, run_agent


def due(kind="bump"):
    it = lead(1)
    it.data["followup_due"] = {"kind": kind, "due_since": "2026-12-20"}
    return it


def test_wording_is_fixed_and_always_opts_out():
    subject, body = compose(lead(1).data, Sender(name="Asha", company="Northwind", offer="Reminders"), "bump")
    assert subject.startswith("Following up") and body.startswith("Hi Meera,") and "reply with \"unsubscribe\"" in body and "Ridgeline Dental 1" in body
    _, closing = compose(lead(1).data, Sender(name="Asha"), "breakup")
    assert "will not write again" in closing


async def test_without_an_email_connection_followups_stay_drafts(tenant):
    ds = await outreach_datasets(tenant, [lead(1)])
    async with agent_call(tenant, "followup_send", config={**SENDER, **ds}, persist=True) as call:
        out = await run_agent(call, [due()])
    assert len(out) == 1 and any("No email connection" in n for n in call.notes)
    rows = await dataset_rows(ds["messages_dataset"])
    assert len(rows) == 1 and rows[0]["kind"] == "followup_bump" and rows[0]["status"] == "draft"
    assert check_output(call.manifest, out) == []


async def test_items_without_a_due_followup_are_left_alone(tenant):
    async with agent_call(tenant, "followup_send", config={}) as call:
        assert len(await run_agent(call, [FlowItem(title="x", data={"email": "a@b.example"})])) == 1
    assert call.rctx.tool_calls == 0
