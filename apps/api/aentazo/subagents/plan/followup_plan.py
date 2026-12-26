"""followup_plan: which leads are due a follow-up. Reads the Leads and Outreach messages datasets (never the network) and
applies fixed timing (aentazo.leads.followup.due_followups): a bump `bump_days` after the first email was SENT, a breakup
`breakup_days` after the bump was sent, each once, only for open leads that have not replied, unsubscribed or been lost.
Outputs one item per due follow-up (lead data + `followup_due`); with nothing due the output is empty and the next step
does nothing. Incoming items pass through unchanged after the due ones."""

from __future__ import annotations

from aentazo.core.db import utcnow
from aentazo.harness.context import AgentCall
from aentazo.leads.followup import due_followups
from aentazo.platform.flow import FlowItem


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    lds = str(call.setting("leads_dataset", "") or "")
    mds = str(call.setting("messages_dataset", "") or "")
    if not (lds and mds):
        await call.log("No Leads or Outreach messages dataset set: no follow-ups planned", "warn")
        return items
    leads = await call.tool("dataset.query", summary=lambda r: {"records": len(r)}, dataset_id=lds, limit=5000)
    msgs = await call.tool("dataset.query", summary=lambda r: {"records": len(r)}, dataset_id=mds, limit=5000)
    due = due_followups(leads or [], msgs or [], utcnow(), bump_days=max(1, int(call.setting("bump_days", 3) or 3)),
                        breakup_days=max(1, int(call.setting("breakup_days", 4) or 4)),
                        max_followups=max(0, min(2, int(call.setting("max_followups", 2)))))
    cap = max(1, int(call.setting("max_followups_per_run", 50) or 50))
    by_id = {str(r.get("lead_id")): r for r in leads or []}
    out = []
    for x in due[:cap]:
        row = dict(by_id[x["lead_id"]])
        row["followup_due"] = {"kind": x["kind"], "due_since": x["due_since"]}
        row["outreach_eligible"] = True
        out.append(FlowItem(title=str(row.get("name") or row.get("company") or row.get("email") or "Lead"), url=row.get("source_url"), data=row))
    if len(due) > cap:
        call.notes.append(f"{len(due) - cap} follow-up(s) were left for the next run (max {cap} per run)")
    call.shared["followup_plan"] = {"due": len(due), "bump": sum(1 for x in due if x["kind"] == "bump"),
                                    "breakup": sum(1 for x in due if x["kind"] == "breakup")}
    await call.log(f"{len(due)} follow-up(s) due ({call.shared['followup_plan']['bump']} bump, {call.shared['followup_plan']['breakup']} breakup)")
    return [*out, *items]
