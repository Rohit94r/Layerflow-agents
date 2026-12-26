"""lead_report_build: deterministic counts of the lead room's own datasets (dataset.query) and the runs waiting for approval
(runs.pending). Puts flat facts in call.shared["report_facts"] (report_summarize narrates them) and the full numbers in
call.shared["lead_report"]. Empty datasets give zeros; nothing is estimated."""

from __future__ import annotations

from typing import Any

from aentazo.harness.context import AgentCall
from aentazo.leads.report import build_report, facts_of
from aentazo.platform.flow import FlowItem

SETTINGS = {"leads": "leads_dataset", "sources": "sources_dataset", "enrichment": "enrichment_dataset",
            "classifications": "classifications_dataset", "campaigns": "campaigns_dataset", "messages": "messages_dataset",
            "proposals": "proposals_dataset", "signals": "signals_dataset", "replies": "replies_dataset",
            "onboarding": "onboarding_dataset"}


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    rows: dict[str, list[dict[str, Any]]] = {}
    for name, key in SETTINGS.items():
        ds = str(call.setting(key, "") or "")
        rows[name] = (await call.tool("dataset.query", summary=lambda r: {"records": len(r)}, dataset_id=ds, limit=5000)) if ds else []
    pending = await call.tool("runs.pending", summary=lambda r: {"runs": len(r)}, limit=200) or []
    rep = build_report(leads=rows["leads"], sources=rows["sources"], enrichment=rows["enrichment"], classifications=rows["classifications"],
                       campaigns=rows["campaigns"], messages=rows["messages"], proposals=rows["proposals"], signals=rows["signals"],
                       pending_runs=pending, replies=rows["replies"], onboarding=rows["onboarding"])
    call.shared["lead_report"] = rep
    call.shared["report_facts"] = facts_of(rep)
    await call.log(f"Counted {rep['leads_total']} lead(s), {rep['pending_approvals']} run(s) waiting for approval")
    return [FlowItem(title="Lead generation report", text=f"{rep['leads_total']} leads", data={"leads_total": rep["leads_total"]})]
