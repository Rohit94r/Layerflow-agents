"""Follow-up Desk ("lead_follow_up"): reply_classify → followup_plan → followup_send → (rag_answer off) → @self."""

from __future__ import annotations

from datetime import timedelta

from aentazo.core.db import utcnow
from aentazo.harness.contracts import check_output
from aentazo.harness.registry import get_registry
from aentazo.platform.flow import FlowItem
from tests.agents.leadgen_enrich_helpers import room_dataset
from tests.agents.outreach_helpers import SENDER
from tests.agents.seo_team_helpers import dataset_rows, run_team, team_context


async def test_replies_stop_outreach_and_due_followups_become_drafts(tenant):
    now = utcnow()
    base = {"status": "open", "outreach_status": "sent"}
    leads = await room_dataset(tenant, "leads", [
        {"lead_id": "ld_a", "name": "Alpha", "first_name": "Asha", "email": "a@alpha.example", **base},
        {"lead_id": "ld_b", "name": "Beta", "email": "b@beta.example", **base},
        {"lead_id": "ld_c", "name": "Gamma", "email": "c@gamma.example", **base}])
    messages = await room_dataset(tenant, "lead-outreach-messages", [
        {"message_id": f"m_{x}", "lead_id": f"ld_{x}", "kind": "welcome", "status": "sent", "sent_at": (now - timedelta(days=5)).isoformat()}
        for x in "abc"])
    replies = await room_dataset(tenant, "lead-replies")
    cfg = {**SENDER, "leads_dataset": leads, "messages_dataset": messages, "replies_dataset": replies}
    reply = FlowItem(title="reply", data={"email": "b@beta.example", "reply_text": "Please remove me from your list"})
    async with team_context(tenant, "lead_follow_up", config=cfg, persist=True) as (rctx, config):
        out = await run_team(rctx, config, [reply])
    status = {r["key"]: r["status"] for r in await dataset_rows(leads)}
    assert status["ld_b"] == "do_not_contact"
    drafts = [r for r in await dataset_rows(messages) if r["kind"] == "followup_bump"]
    assert sorted(r["lead_id"] for r in drafts) == ["ld_a", "ld_c"], "the person who said no gets no follow-up"
    assert all(r["status"] == "draft" and "unsubscribe" in r["body"] for r in drafts), "no email connection: drafts only, opt-out line present"
    facts = rctx.step["team"]["shared"]["report_facts"]
    assert facts["replies_sorted"] == 1 and facts["replies_unsubscribed"] == 1 and facts["followups_due"] == 2
    assert check_output(get_registry().get("lead_follow_up"), out) == []
