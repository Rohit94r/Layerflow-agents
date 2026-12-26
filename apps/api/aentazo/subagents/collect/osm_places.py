"""osm_places: the free Maps finder. For each search in `maps_queries` ("dental clinics in Pune") it reads the businesses that
OpenStreetMap lists with a published phone, email or website (tool osm.places: the public Overpass API, no key). Each place
becomes a lead item with its OSM page as the source and a one-sentence evidence line; nothing is guessed and no personal
profile is read. When a maps connection (SerpApi, Google Places, Apify) is set, that richer provider is used instead
(tool places.search). Incoming items pass through; at most `max_queries` searches and `max_places` places per search per run.
Every search is also written to the lead-sources dataset so the scout can rank it."""

from __future__ import annotations

from aentazo.core.db import utcnow
from aentazo.harness.context import AgentCall
from aentazo.leads.normalize import normalize_lead
from aentazo.leads.osm import parse_query
from aentazo.leads.sources import source_id
from aentazo.platform.flow import FlowItem
from aentazo.queue.jobs import PermanentError, RetryableError
from aentazo.seo.cities import normalise_city
from aentazo.services.fetcher import FetchError

LEAD_FIELDS = ("name", "company", "email", "phone", "city", "website", "industry", "maps_url", "source", "source_url", "source_type",
               "captured_at", "evidence", "rating", "reviews", "source_id", "source_query")


def lead_from_place(place: dict, query: str, provider: str, sid: str) -> dict:
    _, where = parse_query(query)
    addr = place.get("address")
    evidence = f"Listed on {'OpenStreetMap' if provider == 'openstreetmap' else provider} for '{query}': {place['name']}" + (f", {addr}" if addr else "")
    raw = {"name": place["name"], "company": place["name"], "email": place.get("email"), "phone": place.get("phone"),
           "city": where or None, "website": place.get("website"), "industry": place.get("category"), "maps_url": place.get("maps_url"),
           "source": provider, "source_url": place.get("maps_url") or place.get("website"), "source_type": "maps",
           "captured_at": utcnow().isoformat(), "evidence": evidence[:300], "rating": place.get("rating"), "reviews": place.get("reviews"),
           "source_id": sid, "source_query": query}
    lead = normalize_lead({k: raw.get(k) for k in LEAD_FIELDS})
    if lead.get("city"):
        lead["city"] = normalise_city(where)
    return lead


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    from aentazo.platform.connections import DeliveryError

    queries = [str(q).strip() for q in call.setting("maps_queries", []) or [] if str(q).strip()]
    if not queries:
        await call.log("No Maps searches configured (write them like 'dental clinics in Pune'): nothing to look up")
        return items
    max_queries = max(1, int(call.setting("max_queries", 5) or 5))
    per_query = max(1, int(call.setting("max_places", 20) or 20))
    conns = [str(c) for c in call.setting("maps_connection", []) or [] if c]
    sources_ds = str(call.setting("sources_dataset", "") or "")
    found: list[FlowItem] = []
    source_rows = []
    now = utcnow().isoformat()
    for q in queries[:max_queries]:
        await call.check_cancel()
        sid = source_id(None, q, "maps")
        try:
            if conns:
                res = await call.tool("places.search", summary=lambda r: {"places": len((r or {}).get("results") or [])},
                                      connection_id=conns[0], query=q, region=str(call.setting("osm_default_place", "") or ""), limit=per_query)
            else:
                res = await call.tool("osm.places", summary=lambda r: {"places": len((r or {}).get("results") or [])}, query=q,
                                      region=str(call.setting("osm_default_place", "") or ""), limit=per_query)
        except (FetchError, RetryableError, PermanentError, ValueError, DeliveryError) as exc:
            await call.log(f"Maps search '{q}' failed: {exc}", "warn")
            source_rows.append(({"source_id": sid, "source_type": "maps", "query": q, "last_checked": now, "notes": f"Last search failed: {str(exc)[:120]}"}, None))
            continue
        provider = str((res or {}).get("provider") or "openstreetmap")
        places = [p for p in (res or {}).get("results") or [] if p.get("name")][:per_query]
        for p in places:
            lead = lead_from_place(p, q, provider, sid)
            if not (lead.get("email") or lead.get("phone") or lead.get("website")):
                continue
            found.append(FlowItem(title=lead["name"], url=lead.get("source_url"), data=lead))
        source_rows.append(({"source_id": sid, "source_type": "maps", "query": q, "last_checked": now, "robots_allowed": True,
                             "status": "active", "notes": f"{provider}: {len(places)} place(s)"}, None))
    if len(queries) > max_queries:
        call.notes.append(f"{len(queries) - max_queries} Maps search(es) were left for the next run (max {max_queries} per run)")
    if sources_ds and source_rows:
        await call.tool("dataset.upsert", summary=lambda c: c, dataset_id=sources_ds, records=source_rows)
    call.shared["maps_sources"] = {r[0]["source_id"]: r[0].get("query") for r in source_rows}
    await call.log(f"{len(found)} business(es) found from {min(len(queries), max_queries)} Maps search(es)")
    return [*items, *found]
