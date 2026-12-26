"""email_risk: grades the deliverability risk of each lead's email (none, low, medium, high) from fixed rules
(aentazo.leads.emailrisk). A lead whose email was never checked or whose check was `unknown` is checked again with the
email.verify tool (DNS only, nothing is sent to the address). Sets email_status, email_flags, email_risk and
email_risk_reasons on the item and saves email_status + email_risk on the lead row. A `high` risk lead is flagged
`email_high_risk` so outreach skips it (Outreach Composer rule email_unverified for no_mx / invalid)."""

from __future__ import annotations

from aentazo.harness.context import AgentCall
from aentazo.leads.emailrisk import email_risk
from aentazo.platform.flow import FlowItem
from aentazo.queue.jobs import PermanentError, RetryableError
from aentazo.services.fetcher import FetchError

STATUSES = ("valid_mx", "no_mx", "invalid_syntax", "unknown")


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    recheck = bool(call.setting("recheck_unknown", True))
    ds = str(call.setting("leads_dataset", "") or "")
    rows, counts, rechecked = [], {"none": 0, "low": 0, "medium": 0, "high": 0}, 0
    for it in items:
        d = it.data
        email = str(d.get("email") or "").strip().lower()
        if email and recheck and str(d.get("email_status") or "unknown") == "unknown":
            await call.check_cancel()
            try:
                res = await call.tool("email.verify", summary=lambda r: {"status": (r or {}).get("status")}, email=email)
                status = str((res or {}).get("status") or "unknown")
                d["email_status"] = status if status in STATUSES else "unknown"
                d["email_flags"] = [f for f in ("free_webmail", "role_account", "disposable") if (res or {}).get(f)]
                rechecked += 1
            except (FetchError, RetryableError, PermanentError, ValueError) as exc:
                d.setdefault("email_status", "unknown")
                await call.log(f"Email re-check failed: {exc}", "warn")
        risk, why = email_risk(d)
        d["email_risk"], d["email_risk_reasons"] = risk, why
        counts[risk] += 1
        if risk == "high":
            call.flag(it, "email_high_risk")
        if d.get("lead_id") and email:
            rows.append(({"lead_id": d["lead_id"], "email_status": d.get("email_status"), "email_risk": risk}, d.get("source_url")))
    if ds and rows:
        await call.tool("dataset.upsert", summary=lambda c: c, dataset_id=ds, records=rows)
    call.shared["report_facts"] = {"emails_graded": sum(counts.values()) - counts["none"], "emails_low_risk": counts["low"],
                                   "emails_medium_risk": counts["medium"], "emails_high_risk": counts["high"], "emails_rechecked": rechecked}
    await call.log("Email risk: " + ", ".join(f"{k} {v}" for k, v in counts.items() if v))
    return items
