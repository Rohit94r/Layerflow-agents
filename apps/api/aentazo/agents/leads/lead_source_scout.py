"""Lead Source Scout (lead_source_scout), the team's own step after source_discover (and the optional social_signal_scan).

source_discover has just refreshed the lead-sources dataset (start pages, learned sources, searches, Maps queries). Here
every source row gets a deterministic yield_score (aentazo.leads.sources.yield_score: leads it gave + how recently it was
checked; a blocked source scores 0), written back to the dataset, and the run's report ranks the sources. No model: the
same rows always give the same scores."""

from __future__ import annotations

from aentazo.core.db import utcnow
from aentazo.harness.context import AgentCall
from aentazo.leads.sources import yield_score
from aentazo.platform.flow import FlowItem


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    ds = str(call.setting("sources_dataset", "") or "")
    rows = await call.tool("dataset.query", summary=lambda r: {"rows": len(r)}, dataset_id=ds, limit=5000) if ds else []
    now = utcnow()
    scored = []
    for r in rows:
        score = yield_score(r.get("leads_found"), r.get("last_checked"), now, status=r.get("status"))
        scored.append({"source_id": str(r.get("source_id") or r.get("key")), "label": r.get("url") or r.get("query") or r.get("key"),
                       "source_type": r.get("source_type"), "status": r.get("status") or "active", "leads_found": int(r.get("leads_found") or 0),
                       "yield_score": score})
    if ds and scored:
        await call.tool("dataset.upsert", summary=lambda c: c, dataset_id=ds,
                        records=[({"source_id": s["source_id"], "yield_score": s["yield_score"]}, None) for s in scored])
    ranked = sorted(scored, key=lambda s: (-s["yield_score"], str(s["label"])))
    active = sum(1 for s in scored if s["status"] == "active")
    capped = int(call.shared.get("sources_capped") or 0)
    call.shared["report_facts"] = {"sources_total": len(scored), "sources_active": active, "sources_capped": capped,
                                   "top_sources": [{k: s[k] for k in ("label", "source_type", "leads_found", "yield_score")} for s in ranked[:5]]}
    lines = [f"# Lead sources", "", f"{len(scored)} source(s), {active} active" + (f"; {capped} more were not kept (max_sources)" if capped else ""), ""]
    if ranked:
        lines += ["| Source | Type | Leads found | Yield score |", "| --- | --- | --- | --- |"]
        lines += [f"| {s['label']} | {s['source_type'] or ''} | {s['leads_found']} | {s['yield_score']} |" for s in ranked[:20]]
    else:
        lines.append("No sources yet: add directory pages, searches or Maps queries.")
    call.output("report", "\n".join(lines))
    await call.log(f"{len(scored)} source(s) scored")
    return items
