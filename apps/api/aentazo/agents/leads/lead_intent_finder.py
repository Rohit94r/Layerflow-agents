"""Intent Lead Finder (lead_intent_finder), the lead's own step after social_signal_scan → intent_to_lead → lead_dedupe.

The scanner kept public posts that match your buying-intent keywords (job and RFP feeds, forums, communities you listed); the
Intent signals table already holds them. intent_to_lead made prospects from posts on a company's own site and raised the intent
of existing leads the posts name; lead_dedupe dropped prospects already known. Here each remaining prospect is saved in the Leads
dataset as a `new` lead with its post as evidence (consent basis public_business_contact), to be enriched for the contacts its
site publishes. A prospect that never publishes a contact is closed by the scorer as `no_contact`. No profile or name of a person is stored."""

from __future__ import annotations

from aentazo.agents.leads.lead_finder import CONSENT_BASIS, INTERNAL_KEYS
from aentazo.core.db import utcnow
from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    prospects = [it for it in items if it.data.get("source_type") == "intent" and it.data.get("lead_id")]
    ds = str(call.setting("leads_dataset", "") or "")
    rows = []
    for it in prospects:
        d = it.data
        d["status"] = d.get("status") or "new"
        d["consent_basis"] = CONSENT_BASIS
        d.setdefault("captured_at", utcnow().isoformat())
        sig = d.get("intent_signal")
        row = {k: v for k, v in d.items() if k not in INTERNAL_KEYS and v not in (None, "") and k not in ("intent_signal", "name_is_domain")}
        if isinstance(sig, dict):
            row["intent_signal"] = f"{sig.get('title')} ({sig.get('url')})"
        rows.append((row, d.get("source_url")))
    if ds and rows:
        await call.tool("dataset.upsert", summary=lambda c: c, dataset_id=ds, records=rows)
    res = call.shared.get("intent_results") or {}
    call.shared["report_facts"] = {"intent_posts": int(res.get("signals") or 0), "intent_prospects_saved": len(prospects),
                                   "existing_leads_boosted": int(res.get("leads_boosted") or 0)}
    await call.log(f"{len(prospects)} intent prospect(s) saved; {res.get('leads_boosted', 0)} existing lead(s) boosted")
    return items
