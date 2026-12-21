"""reply_classify: fixed phrase rules sort replies and stop outreach to people who said no."""

from __future__ import annotations

import pytest

from aentazo.harness.contracts import check_output
from aentazo.leads.followup import classify_reply
from aentazo.platform.flow import FlowItem
from tests.agents.leadgen_enrich_helpers import room_dataset
from tests.agents.seo_team_helpers import dataset_rows
from tests.harness_helpers import agent_call, run_agent


@pytest.mark.parametrize("text,label", [
    ("Please unsubscribe me. Not interested.", "unsubscribe"), ("I am out of office until Monday", "out_of_office"),
    ("No thanks, we already have a vendor", "not_interested"), ("Sounds good, can you send details and pricing?", "interested"),
    ("How long does setup take?", "question"), ("ok", "unknown"), ("", "unknown")])
def test_rules(text, label):
    assert classify_reply(text)[0] == label


async def test_replies_update_lead_status_and_are_logged(tenant):
    leads = await room_dataset(tenant, "leads", [
        {"lead_id": "ld_1", "email": "a@x.example", "status": "open"}, {"lead_id": "ld_2", "email": "b@x.example", "status": "open"},
        {"lead_id": "ld_3", "email": "c@x.example", "status": "open"}])
    replies = await room_dataset(tenant, "lead-replies")
    items = [FlowItem(title="r1", data={"email": "a@x.example", "reply_text": "Stop emailing me"}),
             FlowItem(title="r2", data={"email": "b@x.example", "reply_text": "Tell me more, interested!"}),
             FlowItem(title="r3", data={"email": "c@x.example", "reply_text": "Do you serve Pune?"}),
             FlowItem(title="not a reply", data={"email": "d@x.example"})]
    async with agent_call(tenant, "reply_classify", config={"leads_dataset": leads, "replies_dataset": replies}, persist=True) as call:
        out = await run_agent(call, items)
    assert [i.title for i in out] == ["not a reply", "r3"], "handled replies leave the flow; a question stays for the answerer"
    status = {r["key"]: r["status"] for r in await dataset_rows(leads)}
    assert status == {"ld_1": "do_not_contact", "ld_2": "replied", "ld_3": "replied"}
    logged = await dataset_rows(replies)
    assert len(logged) == 3 and {r["intent"] for r in logged} == {"unsubscribe", "interested", "question"}
    assert check_output(call.manifest, out) == []
