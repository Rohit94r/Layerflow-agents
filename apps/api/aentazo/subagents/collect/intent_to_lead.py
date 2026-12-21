"""intent_to_lead: buying-intent posts (items from social_signal_scan, data.signal_id) become prospects and score boosts.

1. A post on a company's OWN site (host is not a community or social platform, see aentazo.leads.intent) becomes a candidate
   lead with only its website, the post title as evidence and the post's intent (high / medium / low). The enricher then reads
   that site for the contacts it publishes. Posts on platforms are individuals' posts: they stay in the Intent signals table
   and never become leads, and no name, handle or profile is read.
2. A signal that names an existing lead (its website domain or its full company name) sets `intent` and `intent_signal` on that
   lead in the Leads dataset, which the scorer turns into +20 (high) or +10 (medium).
Signals pass through unchanged."""

from __future__ import annotations

from aentazo.core.db import utcnow
from aentazo.harness.context import AgentCall
from aentazo.leads.intent import candidate, match_leads
from aentazo.platform.flow import FlowItem


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    signals = [it for it in items if it.data.get("signal_id")]
    if not signals:
        await call.log("No intent posts this run: no prospects made")
        return items
    min_intent = str(call.setting("min_intent", "medium") or "medium")
    order = {"low": 1, "medium": 2, "high": 3}
    extra = [str(h) for h in call.setting("platform_hosts", []) or [] if str(h).strip()]
    sig_dicts = [{**it.data, "snippet": it.data.get("snippet") or it.text} for it in signals]
    wanted = [s for s in sig_dicts if order.get(str(s.get("intent")), 0) >= order.get(min_intent, 2)]
    new_items: list[FlowItem] = []
    now = utcnow().isoformat()
    for s in wanted:
        cand = candidate(s, extra)
        if cand is None:
            continue
        cand["captured_at"] = now
        new_items.append(FlowItem(title=cand["name"], url=cand["source_url"], data=cand))
    ds = str(call.setting("leads_dataset", "") or "")
    boosted = 0
    if ds:
        rows = await call.tool("dataset.query", summary=lambda r: {"records": len(r)}, dataset_id=ds, limit=5000)
        matches = match_leads(wanted, [r for r in rows or [] if str(r.get("status") or "") not in ("do_not_contact", "lost")])
        if matches:
            by_id = {str(r.get("lead_id")): r for r in rows}
            upd = [({"lead_id": lid, "intent": m["intent"], "intent_signal": f"{m['title']} ({m['url']})"}, m["url"])
                   for lid, m in matches.items() if str(by_id[lid].get("intent") or "") != m["intent"]]
            boosted = len(upd)
            if upd:
                await call.tool("dataset.upsert", summary=lambda c: c, dataset_id=ds, records=upd)
    call.shared["intent_results"] = {"signals": len(signals), "prospects": len(new_items), "leads_boosted": boosted}
    await call.log(f"{len(signals)} intent post(s): {len(new_items)} prospect site(s), {boosted} existing lead(s) boosted")
    return [*items, *new_items]
