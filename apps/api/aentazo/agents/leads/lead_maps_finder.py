"""Maps Lead Finder (lead_maps_finder), the lead's own step after osm_places → lead_dedupe.

osm_places listed the businesses of each Maps search ("dental clinics in Pune"; OpenStreetMap by default, SerpApi / Google Places /
Apify when a connection is set) and lead_dedupe dropped the ones this room already worked on. Here every remaining place is saved
in the Leads dataset as a `new` lead with its listing page as source, the evidence sentence and the basis for contact
(public_business_contact), and each search's lead count is written back to the lead-sources dataset. The enricher and scorer pick
`new` leads up from the dataset, so this agent also works as a side step. Nothing is invented: a place without a published contact
was already left out."""

from __future__ import annotations

from aentazo.agents.leads.lead_finder import CONSENT_BASIS, INTERNAL_KEYS
from aentazo.core.db import utcnow
from aentazo.harness.context import AgentCall
from aentazo.leads.sources import source_id
from aentazo.platform.flow import FlowItem


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    leads = [it for it in items if it.data.get("source_type") == "maps" and it.data.get("lead_id")]
    ds = str(call.setting("leads_dataset", "") or "")
    rows = []
    for it in leads:
        d = it.data
        d["status"] = d.get("status") or "new"
        d["consent_basis"] = CONSENT_BASIS
        d.setdefault("captured_at", utcnow().isoformat())
        rows.append(({k: v for k, v in d.items() if k not in INTERNAL_KEYS and v not in (None, "")} | {"source_url": d.get("source_url")}, d.get("source_url")))
    if ds and rows:
        await call.tool("dataset.upsert", summary=lambda c: c, dataset_id=ds, records=rows)
    sources = str(call.setting("sources_dataset", "") or "")
    queries = call.shared.get("maps_sources") or {}
    if sources and queries:
        counts = dict.fromkeys(queries, 0)
        for it in leads:
            sid = it.data.get("source_id") or (source_id(None, it.data.get("source_query"), "maps") if it.data.get("source_query") else None)
            if sid in counts:
                counts[sid] += 1
        await call.tool("dataset.upsert", summary=lambda c: c, dataset_id=sources,
                        records=[({"source_id": sid, "leads_found": n}, None) for sid, n in counts.items()])
    facts = call.shared.setdefault("report_facts", {})
    facts.update(maps_leads_saved=len(leads), maps_searches=len(queries))
    await call.log(f"{len(leads)} Maps lead(s) saved from {len(queries)} search(es)")
    return items
