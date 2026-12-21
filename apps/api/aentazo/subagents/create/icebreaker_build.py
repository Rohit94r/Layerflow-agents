"""icebreaker_build: one opening line and up to three talking points per lead from fixed rules (aentazo.leads.icebreaker),
using only facts the lead already has (company, city, industry, size, the public intent post, a Maps rating). With too little
to say there is no icebreaker and the field stays empty; nothing is guessed and no model is used. The outreach writer may
repeat the line because it is part of the lead's own facts. Saves icebreaker and talking_points on the lead row."""

from __future__ import annotations

from aentazo.harness.context import AgentCall
from aentazo.leads.icebreaker import build
from aentazo.platform.flow import FlowItem


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    ds = str(call.setting("leads_dataset", "") or "")
    rows, made = [], 0
    for it in items:
        d = it.data
        line, points = build(d)
        d["icebreaker"], d["talking_points"] = line, points
        made += bool(line)
        if d.get("lead_id") and (line or points):
            rows.append(({"lead_id": d["lead_id"], "icebreaker": line, "talking_points": points}, d.get("source_url")))
    if ds and rows:
        await call.tool("dataset.upsert", summary=lambda c: c, dataset_id=ds, records=rows)
    call.shared["report_facts"] = {"icebreakers_written": made, "leads_without_enough_facts": len(items) - made}
    await call.log(f"{made} icebreaker(s) written from known facts; {len(items) - made} lead(s) had too little to say")
    return items
