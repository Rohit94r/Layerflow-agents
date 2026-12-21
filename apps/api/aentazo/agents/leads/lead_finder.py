"""Lead Finder & Enricher (lead_finder), the lead's own step after url_collect → page_fetch → lead_extract
(→ ai_extract when switched on).

Normalises every contact (email lower-case, phone E.164 with +91 by default, city slug), merges duplicates across
pages and sources (email → domain + phone → name + city), assigns a stable lead_id and saves each lead in the Leads
dataset with its source URL and capture time. Zero duplicates leave this step.

Every lead also keeps `evidence` (the sentence of the page it came from, ≤ 300 characters), `source_type` (directory |
search | maps | website) and `consent_basis` "public_business_contact" (a business contact the business itself published).
The sources source_discover found (start pages, learned sources, searches, Maps queries) arrive as extra start pages through
url_collect → page_fetch → lead_extract; here each source's lead count is written back to the lead-sources dataset
(leads_found) so the Lead Source Scout can rank them."""

from __future__ import annotations

from aentazo.harness.context import AgentCall
from aentazo.leads.known import drop_known
from aentazo.leads.normalize import merge_leads, normalize_lead
from aentazo.core.db import utcnow
from aentazo.leads.sources import source_id
from aentazo.platform.flow import FlowItem

LEAD_KEYS = ("name", "company", "email", "phone", "city", "website", "course", "source", "source_url", "captured_at", "evidence",
             "source_type", "maps_url", "industry", "found_on", "source_id", "source_query")
CONSENT_BASIS = "public_business_contact"
INTERNAL_KEYS = ("dedupe_keys", "sources", "found_by", "found_on", "source_id", "source_query")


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
        d["evidence"] = d.get("evidence") or (f"Contact published on {d['source_url']}"[:300] if d["source_url"] else None)
        d["source_type"] = d.get("source_type") or "website"
        d["captured_at"] = d.get("captured_at") or utcnow().isoformat()
        raw.append(normalize_lead({k: d.get(k) for k in LEAD_KEYS}))
    leads, dupes = merge_leads(raw)
    ds = str(call.setting("leads_dataset", "") or "")
    known = 0
    if ds and leads:  # a lead the room already worked on (open, contacted, won, lost, ...) is not rewritten or scored again
        rows = await call.tool("dataset.query", summary=lambda r: {"records": len(r)}, dataset_id=ds, limit=5000)
        leads, known = drop_known(rows or [], leads)
    out = []
    for lead in leads:
        lead["status"] = "new"
        lead["consent_basis"] = CONSENT_BASIS
        out.append(FlowItem(title=lead.get("name") or lead.get("email") or lead.get("phone") or "Lead", url=lead.get("source_url"),
                            data=lead))
    if ds and leads:
        records = [({k: v for k, v in lead.items() if k not in INTERNAL_KEYS} | {"source_url": lead.get("source_url")},
                    lead.get("source_url")) for lead in leads]
        await call.tool("dataset.upsert", summary=lambda c: c, dataset_id=ds, records=records)
    await _report_source_yield(call, leads)
    call.shared["report_facts"] = {"contacts_found": len(raw), "unique_leads": len(leads), "duplicates_merged": dupes,
                                   "already_known_skipped": known}
    await call.log(f"{len(leads)} new lead(s) from {len(raw)} contact(s); {dupes} duplicate(s) merged"
                   + (f"; {known} already in the Leads table and skipped" if known else ""))
    return out


async def _report_source_yield(call: AgentCall, leads: list[dict]) -> None:
    """leads_found per source this run (a lead counts for the sources it was found on, the page that linked to it and, for
    search / Maps sources, the query)."""
    found: dict[str, str | None] = dict(call.shared.get("lead_sources") or {})
    sources = str(call.setting("sources_dataset", "") or "")
    if not (sources and found):
        return
    counts = dict.fromkeys(found, 0)
    for lead in leads:
        ids = {lead.get("source_id")} | {source_id(u) for u in [*lead.get("sources", []), lead.get("found_on")] if u}
        if lead.get("source_query"):
            ids.add(source_id(None, lead["source_query"], "maps"))
        for sid in ids & set(counts):
            counts[sid] += 1
    rows = [({"source_id": sid, "leads_found": n}, None) for sid, n in counts.items()]
    await call.tool("dataset.upsert", summary=lambda c: c, dataset_id=sources, records=rows)
