"""Onboarding Desk (lead_onboarding), the lead's own step after onboarding_plan_build.

A lead you mark `won` gets a kickoff plan (checklist, contact, first search) in the Onboarding dataset. Here the new plans are
counted for the report and the clients' next action is listed. Nothing is sent to the client: you review the plan in the table."""

from __future__ import annotations

from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    plans = [it for it in items if isinstance(it.data.get("onboarding"), dict)]
    facts = call.shared.setdefault("report_facts", {})
    facts["onboarding_plans_new"] = len(plans)
    await call.log(f"{len(plans)} new onboarding plan(s)")
    return items
