"""classify_icp: fixed keyword rules (aentazo.leads.classify) give every scored lead a business model, offering type, ICP fit,
buyer role, budget fit and timeline fit. It only adds its own fields: score, category and score_breakdown are never touched.
Upserts lead-classifications (key lead_id) and icp_class / buyer_role on the lead."""

from __future__ import annotations

from aentazo.core.db import utcnow
from aentazo.harness.context import AgentCall
from aentazo.leads.classify import classify
from aentazo.platform.flow import FlowItem


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    cds = str(call.setting("classifications_dataset", "") or "")
    lds = str(call.setting("leads_dataset", "") or "")
    threshold = call.setting("budget_threshold", None)
    max_days = call.setting("max_timeline_days", 90)
    now = utcnow().isoformat()
    cls_rows, lead_rows = [], []
    done = 0
    for it in items:
        d = it.data
        if not d.get("lead_id"):
            continue
        res = classify(d, icp_industries=list(call.setting("icp_industries", []) or []),
                       icp_business_models=list(call.setting("icp_business_models", []) or []),
                       decision_roles=list(call.setting("decision_roles", []) or []) or None,
                       budget_threshold=float(threshold) if threshold is not None else None,
                       max_timeline_days=float(max_days) if max_days else None, text=it.text or "")
        rules = res.pop("rules")
        d.update(res)
        d["classification_rules"] = rules
        done += 1
        cls_rows.append(({"lead_id": d["lead_id"], "company": d.get("company"), "business_model": res["business_model"],
                          "offering_type": res["offering_type"], "icp_class": res["icp_class"], "icp_fit": res["icp_fit"],
                          "buyer_role": res["buyer_role"], "budget_fit": res["budget_fit"], "timeline_fit": res["timeline_fit"],
                          "rules_matched": rules, "classified_at": now}, d.get("source_url")))
        lead_rows.append(({"lead_id": d["lead_id"], "icp_class": res["icp_class"], "buyer_role": res["buyer_role"]}, d.get("source_url")))
    if cds and cls_rows:
        await call.tool("dataset.upsert", summary=lambda c: c, dataset_id=cds, records=cls_rows)
    if lds and lead_rows:
        await call.tool("dataset.upsert", summary=lambda c: c, dataset_id=lds, records=lead_rows)
    await call.log(f"Classified {done} lead(s) with fixed rules (score and category unchanged)")
    return items
