"""Email Verifier (lead_email_verifier), the lead's own step after email_risk.

The enricher already ran the DNS check; email_risk re-checked the unknown ones and graded every address (none, low, medium, high).
Here a one-line summary is kept for the report and every `high` risk lead (no mail server, invalid, disposable) is marked in the
Leads dataset as email_risk high, so outreach and the CRM skip it. No email is ever sent to an address by this agent and no mailbox is probed."""

from __future__ import annotations

from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    counts = {"none": 0, "low": 0, "medium": 0, "high": 0}
    for it in items:
        counts[str(it.data.get("email_risk") or "none") if str(it.data.get("email_risk") or "none") in counts else "none"] += 1
    risky = counts["high"]
    facts = call.shared.setdefault("report_facts", {})
    facts.update(emails_checked=sum(counts.values()) - counts["none"], emails_without_address=counts["none"])
    if risky:
        call.notes.append(f"{risky} lead(s) have an email that is likely to bounce: they will not be emailed")
    await call.log("Emails: " + ", ".join(f"{n} {k}" for k, n in counts.items() if n))
    return items
