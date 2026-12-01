"""crm_push: qualifying leads only, after approval, through the allowlisted REST connection; every attempt recorded."""

from __future__ import annotations

import json

import pytest

from aentazo.harness.contracts import check_output
from aentazo.platform.flow import FlowItem
from aentazo.platform.runtime import AwaitingApproval
from tests.agents.ops_helpers import crm_connection
from tests.conftest import CRM_INBOX
from tests.harness_helpers import agent_call, run_agent


def leads() -> list[FlowItem]:
    return [FlowItem(title="Riya", data={"lead_id": "ld_aaaaaaaaaaaa", "name": "Riya", "email": "riya@brightpath.example", "category": "hot",
                                         "score": 90, "owner": "pune-desk@college.example", "internal_note": "never sent"}),
            FlowItem(title="Cold", data={"lead_id": "ld_bbbbbbbbbbbb", "name": "Cold", "category": "cold", "score": 10})]


async def test_without_a_connection_leads_stay_in_the_dataset(tenant):
    async with agent_call(tenant, "crm_push", persist=True) as call:
        out = await run_agent(call, leads())
    assert out[0].data["crm_status"] == "not_configured" and "crm_status" not in out[1].data
    assert check_output(call.manifest, out) == []


async def test_nothing_is_sent_without_approval(authed, tenant):
    conn = await crm_connection(authed)
    before = len(CRM_INBOX)
    async with agent_call(tenant, "crm_push", config={"crm_connection": [conn]}, persist=True) as call:
        with pytest.raises(AwaitingApproval):
            await run_agent(call, leads())
    assert len(CRM_INBOX) == before


async def test_approved_push_sends_lead_fields_only_and_records_delivery(authed, tenant):
    conn = await crm_connection(authed)
    before = len(CRM_INBOX)
    async with agent_call(tenant, "crm_push", config={"crm_connection": [conn], "crm_min_category": "warm"}, persist=True,
                          step={"approved": True}) as call:
        out = await run_agent(call, leads())
    assert len(CRM_INBOX) == before + 1, "only the hot lead qualifies"
    sent = json.loads(CRM_INBOX[-1].content)
    assert sent["email"] == "riya@brightpath.example" and sent["category"] == "hot" and "internal_note" not in sent
    assert str(CRM_INBOX[-1].url) == "https://crm.example.com/api/leads"
    crm = out[0].data["crm"]
    assert crm["status"] == "sent" and crm["http_status"] == 201 and crm["response_id"].startswith("lead-")
    assert out[0].data["crm_status"] == "sent" and "crm" not in out[1].data
    assert check_output(call.manifest, out) == []
