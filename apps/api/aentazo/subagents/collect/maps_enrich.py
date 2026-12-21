"""maps_enrich: fill what a Maps listing publishes about the company (phone, website, maps_url, industry from its
category) for leads still missing them, with the places.search tool (SerpApi, Google Places or Apify connection).

Without a maps_connection this step only adds a note and passes every item through untouched. A listing is used only
when its name matches the lead's company (aentazo.leads.enrich.same_company: equal words, or the shorter name's words all
in the longer): no match means nothing is filled. Only EMPTY fields are filled. Each sought field gets an attempt
(step maps): found, not_found, error (the search failed) or skipped (no company name to search for)."""

from __future__ import annotations

from aentazo.harness.context import AgentCall
from aentazo.leads.enrich import add_attempts, attempt, ensure_lead_id, fill, is_empty, same_company
from aentazo.platform.flow import FlowItem
from aentazo.queue.jobs import PermanentError, RetryableError
from aentazo.services.fetcher import FetchError

SOUGHT = {"phone": "phone", "website": "website", "maps_url": "maps_url", "industry": "category"}


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    from aentazo.platform.connections import DeliveryError

    conns = [str(c) for c in call.setting("maps_connection", []) or [] if c]
    for it in items:
        ensure_lead_id(it)
    if not conns:
        note = "No maps connection configured: the Maps listing step was skipped"
        call.notes.append(note)
        await call.log(note)
        return items
    region = str(call.setting("region", "IN"))
    searched = filled = 0
    for it in items:
        d = it.data
        todo = [f for f in SOUGHT if is_empty(d.get(f))]
        if not todo:
            continue
        company = str(d.get("company") or d.get("name") or "").strip()
        if not company:
            add_attempts(it, *(attempt(f, "maps", "maps", "skipped") for f in todo))
            continue
        await call.check_cancel()
        query = f"{company} {d.get('city') or ''}".strip()
        try:
            res = await call.tool("places.search", summary=lambda r: {"places": len((r or {}).get("results") or [])},
                                  connection_id=conns[0], query=query, region=region, limit=5)
        except (FetchError, RetryableError, ValueError, PermanentError, DeliveryError) as exc:
            add_attempts(it, *(attempt(f, "maps", "maps", "error") for f in todo))
            await call.log(f"Maps search failed: {exc}", "warn")
            continue
        searched += 1
        provider = str((res or {}).get("provider") or "maps")
        match = next((p for p in (res or {}).get("results") or [] if same_company(p.get("name"), company)), None)
        for f in todo:
            value = (match or {}).get(SOUGHT[f])
            if value and fill(d, f, value):
                filled += 1
                add_attempts(it, attempt(f, "maps", provider, "found", value=value, source_url=(match or {}).get("maps_url")))
            else:
                add_attempts(it, attempt(f, "maps", provider, "not_found"))
    await call.log(f"Maps searched for {searched} lead(s); {filled} fact(s) filled")
    return items
