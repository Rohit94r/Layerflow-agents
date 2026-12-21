"""A kickoff plan for a lead that became a client (status `won`): a fixed checklist, filled only with what the lead's record
already says. Idea mapped from the onboarding-kickoff skill of aiagentwithdhruv/skills (MIT, (c) 2026 Dhruv Tomar): find the
client's target audience, build the lead list and campaigns, set up replies, send a summary. Nothing here contacts anyone."""

from __future__ import annotations

from typing import Any

from aentazo.leads.outreach import message_id

CHECKLIST = (
    ("confirm_scope", "Confirm what you will deliver, the start date and who the contact is"),
    ("share_access", "Ask for the access and files the work needs"),
    ("target_search", "Write the first lead search from the client's service and place"),
    ("first_campaign", "Prepare the first outreach campaign for the client's own audience"),
    ("reply_handling", "Agree who answers replies and which questions need the client"),
    ("kickoff_summary", "Send a written summary of what happens in the first two weeks"),
)


def plan_id(lead_id: str) -> str:
    return message_id(lead_id, "onboarding").replace("msg_", "onb_")


def build_plan(d: dict[str, Any]) -> dict[str, Any]:
    company = " ".join(str(d.get("company_short") or d.get("company") or d.get("name") or "").split())
    industry = " ".join(str(d.get("industry") or "").split())
    city = " ".join(str(d.get("city") or "").split()).title()
    query = f"{industry} in {city}" if industry and city else None
    steps = [{"step": k, "text": t, "done": False} for k, t in CHECKLIST]
    if query is None:
        for s in steps:
            if s["step"] == "target_search":
                s["text"] += " (service or place not known yet: ask the client)"
    return {"plan_id": plan_id(str(d.get("lead_id"))), "lead_id": d.get("lead_id"), "company": company or None,
            "contact_email": d.get("email"), "first_search": query, "checklist": steps, "status": "open"}
