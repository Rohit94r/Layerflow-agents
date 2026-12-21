"""onboarding_plan_build: a kickoff checklist for every lead that became a client (status `won`, or any status listed in
`onboarding_statuses`), from fixed steps (aentazo.leads.onboarding) filled with what the lead's record already says (company,
contact email, a first search from its industry and city). One plan per lead, saved once in the onboarding dataset; an
existing plan is never overwritten, so ticked steps stay ticked. Nothing is sent to the client here."""

from __future__ import annotations

from aentazo.core.db import utcnow
from aentazo.harness.context import AgentCall
from aentazo.leads.onboarding import build_plan, plan_id
from aentazo.platform.flow import FlowItem
from aentazo.queue.jobs import PermanentError


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    wanted = {str(s).strip().lower() for s in call.setting("onboarding_statuses", ["won"]) or ["won"]}
    lds = str(call.setting("leads_dataset", "") or "")
    ods = str(call.setting("onboarding_dataset", "") or "")
    if not (lds and ods):
        await call.log("No Leads or Onboarding dataset set: no plans made", "warn")
        return items
    leads = await call.tool("dataset.query", summary=lambda r: {"records": len(r)}, dataset_id=lds, limit=5000)
    existing = {str(r.get("plan_id")) for r in await call.tool("dataset.query", summary=lambda r: {"records": len(r)}, dataset_id=ods, limit=5000) or []}
    out, rows = [], []
    now = utcnow().isoformat()
    for lead in leads or []:
        if str(lead.get("status") or "").lower() not in wanted or not lead.get("lead_id"):
            continue
        plan = build_plan(lead)
        if plan["plan_id"] in existing:
            continue
        rows.append(({**plan, "created_at": now}, lead.get("source_url")))
        out.append(FlowItem(title=f"Onboarding: {plan['company'] or lead.get('email') or lead['lead_id']}", url=lead.get("source_url"),
                            data={**lead, "onboarding": plan}))
    if rows:
        try:
            await call.tool("dataset.upsert", summary=lambda c: c, dataset_id=ods, records=rows)
        except PermanentError as exc:
            await call.log(f"Onboarding plans could not be saved: {exc}", "warn")
            return items
    call.shared["report_facts"] = {"onboarding_plans_made": len(out), "onboarding_plans_existing": len(existing)}
    await call.log(f"{len(out)} onboarding plan(s) made ({len(existing)} already existed)")
    return [*items, *out]
