"""personalise_names: first name and short company name for outreach (pure functions in aentazo.leads.names, no model).
A name that cannot be known without guessing stays empty. Upserts first_name / company_short on the lead."""

from __future__ import annotations

from aentazo.harness.context import AgentCall
from aentazo.leads.names import company_short, first_name
from aentazo.platform.flow import FlowItem


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    ds = str(call.setting("leads_dataset", "") or "")
    nick = bool(call.setting("use_nicknames", False))
    rows = []
    named = empty = 0
    for it in items:
        d = it.data
        if not d.get("lead_id"):
            continue
        fn = first_name(d.get("name"), d.get("email"), nicknames=nick)
        comp = str(d.get("company") or "")
        # normalisation fills company with the person's name when no company was given: that is not a company
        cs = "" if comp.strip().lower() == str(d.get("name") or "").strip().lower() else company_short(comp)
        d["first_name"], d["company_short"] = fn, cs
        named += 1 if fn else 0
        empty += 0 if fn else 1
        rows.append(({"lead_id": d["lead_id"], "first_name": fn, "company_short": cs}, d.get("source_url")))
    if ds and rows:
        await call.tool("dataset.upsert", summary=lambda c: c, dataset_id=ds, records=rows)
    await call.log(f"First names: {named} found, {empty} left empty (never guessed)")
    return items
