"""Research Brief (lead_research_brief), the lead's own step after icebreaker_build.

Every lead now has an icebreaker and up to three talking points built from its own facts. Here the brief is summarised for the
report (how many leads can be personalised, how many have too little to say) and the leads without enough facts are flagged
`needs_more_facts`, so a salesperson knows why an email stays generic. No model, no network, nothing invented."""

from __future__ import annotations

from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    ready = 0
    for it in items:
        if it.data.get("icebreaker"):
            ready += 1
        elif it.data.get("email") or it.data.get("phone"):
            call.flag(it, "needs_more_facts")
    facts = call.shared.setdefault("report_facts", {})
    facts.update(leads_personalised=ready, leads_needing_facts=max(0, len(items) - ready))
    await call.log(f"{ready} of {len(items)} lead(s) have a personal opening line")
    return items
