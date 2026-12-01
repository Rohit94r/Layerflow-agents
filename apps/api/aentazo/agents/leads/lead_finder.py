"""Lead Finder & Enricher (lead_finder), the lead's own step after url_collect → page_fetch → lead_extract
(→ ai_extract when switched on).

Normalises every contact (email lower-case, phone E.164 with +91 by default, city slug), merges duplicates across
pages and sources (email → domain + phone → name + city), assigns a stable lead_id and saves each lead in the Leads
dataset with its source URL and capture time. Zero duplicates leave this step."""

from __future__ import annotations

from aentazo.harness.context import AgentCall
from aentazo.leads.normalize import merge_leads, normalize_lead
from aentazo.core.db import utcnow
from aentazo.platform.flow import FlowItem

LEAD_KEYS = ("name", "company", "email", "phone", "city", "website", "course", "source", "source_url", "captured_at")


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    raw = []
    for it in items:
        d = dict(it.data)
        fields = d.get("fields") if isinstance(d.get("fields"), dict) else {}
        for k in ("name", "company", "city", "email", "phone"):
            if not d.get(k) and fields.get(k):
                d[k] = fields[k]
        if not (d.get("email") or d.get("phone")):
            continue
        d["source_url"] = d.get("source_url") or it.url
        d["source"] = d.get("source") or "public_page"
        d["captured_at"] = d.get("captured_at") or utcnow().isoformat()
        raw.append(normalize_lead({k: d.get(k) for k in LEAD_KEYS}))
    leads, dupes = merge_leads(raw)
    out = []
    for lead in leads:
        lead["status"] = "new"
        out.append(FlowItem(title=lead.get("name") or lead.get("email") or lead.get("phone") or "Lead", url=lead.get("source_url"),
                            data=lead))
    ds = str(call.setting("leads_dataset", "") or "")
    if ds and leads:
        records = [({k: v for k, v in lead.items() if k not in ("dedupe_keys", "sources", "found_by")} | {"source_url": lead.get("source_url")},
                    lead.get("source_url")) for lead in leads]
        await call.tool("dataset.upsert", summary=lambda c: c, dataset_id=ds, records=records)
    call.shared["report_facts"] = {"contacts_found": len(raw), "unique_leads": len(leads), "duplicates_merged": dupes}
    await call.log(f"{len(leads)} unique lead(s) from {len(raw)} contact(s); {dupes} duplicate(s) merged")
    return out
