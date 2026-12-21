"""followup_plan: bump after 3 days, breakup 4 days after the bump, once each, only for open leads that have not replied."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from aentazo.harness.contracts import check_output
from aentazo.leads.followup import due_followups
from tests.agents.leadgen_enrich_helpers import room_dataset
from tests.harness_helpers import agent_call, run_agent

NOW = datetime(2026, 12, 21, tzinfo=timezone.utc)


def msg(lead, kind, days_ago, status="sent"):
    return {"message_id": f"m_{lead}_{kind}", "lead_id": lead, "kind": kind, "status": status, "sent_at": (NOW - timedelta(days=days_ago)).isoformat()}


def lead(lid, **kw):
    return {"lead_id": lid, "email": f"{lid}@x.example", "status": "open", "outreach_status": "sent", **kw}


def test_timing_rules():
    leads = [lead("a"), lead("b"), lead("c"), lead("d"), lead("e", status="replied"), lead("f", outreach_status=""), lead("g")]
    msgs = [msg("a", "welcome", 4), msg("b", "welcome", 2), msg("c", "welcome", 9), msg("c", "followup_bump", 5),
            msg("d", "welcome", 9), msg("d", "followup_bump", 2), msg("e", "welcome", 9), msg("f", "welcome", 9),
            msg("g", "welcome", 20), msg("g", "followup_bump", 12), msg("g", "followup_breakup", 5)]
    got = {(x["lead_id"], x["kind"]) for x in due_followups(leads, msgs, NOW)}
    assert got == {("a", "bump"), ("c", "breakup")}
    assert due_followups(leads, msgs, NOW, max_followups=0) == []
    assert {(x["lead_id"]) for x in due_followups(leads, msgs, NOW, max_followups=1)} == {"a"}


async def test_followup_plan_outputs_one_item_per_due_followup(tenant):
    from aentazo.core.db import utcnow

    now = utcnow()
    leads = await room_dataset(tenant, "leads", [lead("a", name="Alpha"), lead("b", name="Beta")])
    msgs = await room_dataset(tenant, "lead-outreach-messages", [
        {"message_id": "m1", "lead_id": "a", "kind": "welcome", "status": "sent", "sent_at": (now - timedelta(days=5)).isoformat()},
        {"message_id": "m2", "lead_id": "b", "kind": "welcome", "status": "sent", "sent_at": (now - timedelta(days=1)).isoformat()}])
    async with agent_call(tenant, "followup_plan", config={"leads_dataset": leads, "messages_dataset": msgs}, persist=True) as call:
        out = await run_agent(call, [])
    assert [(i.data["lead_id"], i.data["followup_due"]["kind"]) for i in out] == [("a", "bump")]
    assert out[0].data["outreach_eligible"] is True and call.shared["followup_plan"]["due"] == 1
    assert check_output(call.manifest, out) == []
