"""Lead Generation Reporter (@self step, after lead_report_build and report_summarize): saves one lead-reports row and
publishes the final markdown report (the narrative of report_summarize, when present, then every count and the pending
actions). All numbers come from lead_report_build; nothing is computed from a model."""

from __future__ import annotations

import re

from aentazo.core.db import utcnow
from aentazo.harness.context import AgentCall
from aentazo.leads.report import markdown
from aentazo.platform.flow import FlowItem


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    rep = call.shared.get("lead_report")
    if rep is None:
        from aentazo.leads.report import build_report

        rep = build_report(leads=[], sources=[], enrichment=[], classifications=[], campaigns=[], messages=[], proposals=[], signals=[],
                           pending_runs=[])
    now = utcnow()
    title = str(call.setting("report_title", "") or f"{call.primary.name} report")
    previous = str(call.rctx.outputs.get("report") or "")
    narrative = ""
    if previous:  # report_summarize wrote "# title", an optional narrative paragraph, then its fact lines
        lines = [ln for ln in previous.split("\n")[1:]]
        first = next((ln for ln in lines if ln.strip()), "")
        if first and not first.startswith(("-", "#")):
            narrative = first.strip()
    md = "\n".join([f"# {title}", "", *([narrative, ""] if narrative else []), markdown(rep)])
    report_id = "lr_" + now.strftime("%Y%m%d%H%M%S") + "_" + re.sub(r"\D", "", now.strftime("%f"))[:3]
    ds = str(call.setting("reports_dataset", "") or "")
    row = {"report_id": report_id, "generated_at": now.isoformat(), "leads_total": rep["leads_total"], "hot": rep["hot"],
           "warm": rep["warm"], "cold": rep["cold"], "by_source": rep["by_source"], "by_owner": rep["by_owner"],
           "enrichment_coverage": rep["enrichment_coverage"], "emails_verified": rep["emails_verified"],
           "outreach_sent": rep["outreach_sent"], "pending_approvals": rep["pending_approvals"],
           "pending_actions": rep["pending_actions"], "summary": narrative or rep["summary"], "facts_known": rep["facts_known"]}
    if ds:
        await call.tool("dataset.upsert", summary=lambda c: c, dataset_id=ds, records=[(row, None)])
    call.output("report", md)
    await call.log(f"Lead report {report_id}: {rep['leads_total']} lead(s), {len(rep['pending_actions'])} pending action(s)")
    return [FlowItem(title=title, text=md[:500], data={**row, "report_id": report_id})]
