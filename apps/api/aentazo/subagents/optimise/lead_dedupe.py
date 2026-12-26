"""lead_dedupe: a lead this room already worked on is not found, written or scored again. Each incoming lead item is matched
(email, domain + phone, name + city; aentazo.leads.known) against the Leads dataset. A match whose row is still `new` keeps
that row's lead_id; a match whose row already moved on (open, contacted, won, lost, do_not_contact, ...) is dropped from this
run and counted. Items that are not leads pass through. Duplicates inside the batch are merged (merge_leads) first."""

from __future__ import annotations

from aentazo.harness.context import AgentCall
from aentazo.leads.known import drop_known
from aentazo.leads.normalize import merge_leads
from aentazo.platform.flow import FlowItem

LEAD_SOURCES = ("maps", "intent", "directory", "search", "website")


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    ds = str(call.setting("leads_dataset", "") or "")
    lead_items = [it for it in items if it.data.get("source_type") in LEAD_SOURCES
                  and (it.data.get("email") or it.data.get("phone") or it.data.get("website"))]
    others = [it for it in items if it not in lead_items]
    if not lead_items:
        return items
    merged, in_batch = merge_leads([dict(it.data) for it in lead_items])
    rows = await call.tool("dataset.query", summary=lambda r: {"records": len(r)}, dataset_id=ds, limit=5000) if ds else []
    fresh, known = drop_known(rows or [], merged)
    internal = ("dedupe_keys", "sources")
    out = [FlowItem(title=str(x.get("name") or x.get("company") or x.get("website") or "Lead"), url=x.get("source_url"),
                    data={k: v for k, v in x.items() if k not in internal}) for x in fresh]
    facts = call.shared.setdefault("report_facts", {})
    facts["duplicates_merged"] = int(facts.get("duplicates_merged") or 0) + in_batch
    facts["already_known_skipped"] = int(facts.get("already_known_skipped") or 0) + known
    await call.log(f"{len(out)} new lead(s); {known} already known and skipped; {in_batch} duplicate(s) merged in this batch")
    return [*others, *out]
