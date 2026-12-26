"""Outreach Composer (outreach_composer), the lead's own step: decides WHO may be contacted; the sub-agents that follow
(welcome_email_build → proposal_build → campaign_build → telegram_notify) write and send.

Selection (deterministic): items that arrive with lead data (from the Lead Scorer, Lead Desk webhook or Autopilot) win;
otherwise the Leads dataset is read: status open, category in `outreach_categories`, email not invalid / without a mail
server, no outreach yet, best score first, at most `max_leads`. Every item gets `outreach_eligible` (+ `outreach_skip`
with the reason), so later steps act on exactly the same set. `outreach_mode: welcome` (the Lead Desk) limits the room to
welcome emails. Nothing is sent here."""

from __future__ import annotations

from typing import Any

from aentazo.harness.context import AgentCall
from aentazo.leads.outreach import categories_from, eligibility
from aentazo.platform.flow import FlowItem


def item_from_row(row: dict[str, Any]) -> FlowItem:
    return FlowItem(title=str(row.get("name") or row.get("company") or row.get("email") or "Lead"), url=row.get("source_url") or None,
                    data=dict(row))


def rank(d: dict[str, Any]) -> tuple[int, str]:
    return (-int(d.get("score") or 0), str(d.get("lead_id") or d.get("email") or ""))


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    cats = categories_from(call.setting)
    cap = max(1, int(call.setting("max_leads", 50) or 50))
    mode = str(call.setting("outreach_mode", "full") or "full")
    incoming = [it for it in items if it.data.get("lead_id") or it.data.get("email")]
    source = "incoming"
    if incoming:
        pool = incoming
    else:
        source = "dataset"
        ds = str(call.setting("leads_dataset", "") or "")
        if not ds:
            await call.log("No leads were passed in and no Leads dataset is set: nothing to contact", "warn")
            return items
        rows = await call.tool("dataset.query", summary=lambda r: {"records": len(r)}, dataset_id=ds, limit=5000)
        pool = [item_from_row(r) for r in rows or [] if r.get("email")]
    skipped: dict[str, int] = {}
    chosen: list[FlowItem] = []
    for it in sorted(pool, key=lambda i: rank(i.data)):
        why = eligibility(it.data, cats)
        if why is None and len(chosen) >= cap:
            why = "over_max_leads"
        it.data["outreach_eligible"] = why is None
        if why:
            it.data["outreach_skip"] = why
            skipped[why] = skipped.get(why, 0) + 1
        else:
            it.data.pop("outreach_skip", None)
            chosen.append(it)
    out = chosen + [it for it in pool if not it.data["outreach_eligible"]]
    out += [it for it in items if it not in pool]
    call.shared["outreach_selection"] = {"source": source, "mode": mode, "eligible": len(chosen), "skipped": skipped}
    note = f"{len(chosen)} lead(s) selected from {source} ({', '.join(cats)})" + (f"; skipped: {skipped}" if skipped else "")
    if mode == "welcome":
        note += "; welcome mode: only welcome emails are prepared"
    if skipped.get("over_max_leads"):
        call.notes.append(f"{skipped['over_max_leads']} lead(s) were left for the next run (max {cap} per run)")
    await call.log(note)
    return out
