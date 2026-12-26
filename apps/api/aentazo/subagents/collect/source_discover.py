"""source_discover: the public sources the Lead Room reads, as items (url + data {source_url, source_type, query, source_id}).

Sources, in order: the start_urls you listed (directory), the active rows of the lead-sources dataset (what the room has
learned: paused / blocked rows are skipped), news / web search results for search_queries (search), and Maps listings for
maps_queries (maps; free OpenStreetMap listings, or your SerpApi / Google Places / Apify connection when one is set). A maps place keeps its published data on
item.data.maps (name, phone, website, maps_url, address, category) so later steps never lose it; its item URL is the
place's own website (a place without a website has no page to read, only its listing).

De-duplicated by canonical URL, capped at max_sources (the cap is reported, never silent). Every source is upserted into
the lead-sources dataset (status active for a new row; an existing row keeps its status) with last_checked. Incoming items
pass through first. The ids of the sources found go to call.shared["lead_sources"] so the Lead Finder can report yield."""

from __future__ import annotations

from typing import Any

from aentazo.core.db import utcnow
from aentazo.harness.context import AgentCall
from aentazo.leads.sources import source_id, source_key
from aentazo.platform.flow import FlowItem
from aentazo.queue.jobs import PermanentError, RetryableError
from aentazo.services.canonical import canonicalize
from aentazo.services.feeds import FeedParseError
from aentazo.services.fetcher import FetchError


def _list(call: AgentCall, key: str) -> list[str]:
    return [str(v).strip() for v in call.setting(key, []) or [] if str(v).strip()]


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    from aentazo.platform.connections import DeliveryError

    cap = max(1, int(call.setting("max_sources", 50)))
    per_query = max(1, int(call.setting("results_per_query", 5)))
    region, language = str(call.setting("region", "IN")), str(call.setting("language", "en"))
    hours = int(call.setting("search_hours", 720))
    dataset = str(call.setting("sources_dataset", "") or "")
    conns = [str(c) for c in call.setting("maps_connection", []) or [] if c]
    maps_queries = _list(call, "maps_queries")

    known: dict[str, dict[str, Any]] = {}  # source_id -> existing row
    if dataset:
        for row in await call.tool("dataset.query", summary=lambda r: {"rows": len(r)}, dataset_id=dataset, limit=5000):
            known[str(row.get("source_id") or row.get("key"))] = row

    seen = {canonicalize(it.url) for it in items if it.url}
    found: list[FlowItem] = []
    skipped = 0

    def add(url: str | None, source_type: str, query: str | None = None, maps: dict | None = None, title: str | None = None) -> None:
        nonlocal skipped
        if url and not url.startswith(("http://", "https://")):
            return
        sid = source_id(url or (maps or {}).get("maps_url"), query, source_type)
        key = source_key(url or (maps or {}).get("maps_url"), query, source_type)
        if not url and not maps:
            return
        if key in seen:
            return
        if len(found) >= cap:
            skipped += 1
            return
        seen.add(key)
        data: dict[str, Any] = {"source_url": url or (maps or {}).get("maps_url"), "source_type": source_type, "query": query,
                                "source_id": sid}
        if maps:
            data["maps"] = {k: maps.get(k) for k in ("name", "phone", "website", "maps_url", "address", "category", "place_id")
                            if maps.get(k) not in (None, "")}
        found.append(FlowItem(title=(title or "").strip() or url or (maps or {}).get("name") or "Source", url=url, data=data))

    for u in _list(call, "start_urls"):
        add(u, "directory")
    learned_maps: list[str] = []
    learned_urls: list[tuple[str, str, str | None]] = []
    for sid, row in known.items():
        if str(row.get("status") or "active") in ("paused", "blocked"):
            continue
        stype = str(row.get("source_type") or "directory")
        if row.get("url"):
            learned_urls.append((str(row["url"]), stype, row.get("query")))
        elif stype == "maps" and row.get("query"):
            learned_maps.append(str(row["query"]))

    queries = list(dict.fromkeys(maps_queries + learned_maps))
    if queries:
        # Free by default: OpenStreetMap through osm.places. A SerpApi / Google Places / Apify connection is the richer option.
        for q in queries:
            await call.check_cancel()
            try:
                if conns:
                    res = await call.tool("places.search", summary=lambda r: {"places": len((r or {}).get("results") or [])},
                                          connection_id=conns[0], query=q, region=region, limit=per_query)
                else:
                    res = await call.tool("osm.places", summary=lambda r: {"places": len((r or {}).get("results") or [])},
                                          query=q, region="", limit=per_query)
            except (FetchError, RetryableError, ValueError, PermanentError, DeliveryError) as exc:
                await call.log(f"Maps search '{q}' failed: {exc}", "warn")
                continue
            for place in (res or {}).get("results") or []:
                add(place.get("website"), "maps", q, maps=place, title=place.get("name"))

    for url, stype, query in learned_urls:  # after the Maps results, so a place keeps its listing data
        add(url, stype, query)

    for q in _list(call, "search_queries"):
        await call.check_cancel()
        try:
            results = await call.tool("web.search", summary=lambda r: {"results": len(r)}, query=q, region=region, language=language,
                                      hours=hours, limit=per_query)
        except (FetchError, FeedParseError, RetryableError, ValueError) as exc:
            await call.log(f"Search '{q}' failed: {exc}", "warn")
            continue
        for r in results or []:
            add(r.get("url"), "search", q, title=r.get("title"))

    now = utcnow().isoformat()
    call.shared["lead_sources"] = {it.data["source_id"]: it.data["source_url"] for it in found}
    rows = []
    for it in found:
        sid = it.data["source_id"]
        row = {"source_id": sid, "url": it.url, "source_type": it.data["source_type"], "query": it.data.get("query"), "last_checked": now}
        if it.data.get("maps"):
            row["notes"] = "Maps listing: " + str(it.data["maps"].get("name") or "")
        if sid not in known:
            row["status"] = "active"
        rows.append((row, it.url))
    if queries:
        for q in queries:  # the query itself is a source too: its yield is what the scout ranks
            sid = source_id(None, q, "maps")
            row = {"source_id": sid, "source_type": "maps", "query": q, "last_checked": now}
            if sid not in known:
                row["status"] = "active"
            rows.append((row, None))
            call.shared["lead_sources"][sid] = None
    if dataset and rows:
        await call.tool("dataset.upsert", summary=lambda c: c, dataset_id=dataset, records=rows)
    if skipped:
        note = f"{skipped} more source(s) found but not kept: the max_sources budget ({cap}) was reached"
        call.notes.append(note)
        await call.log(note, "warn")
    call.shared["sources_capped"] = skipped
    await call.log(f"{len(found)} source(s) discovered")
    return list(items) + found
