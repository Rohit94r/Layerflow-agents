"""enrich_email: check each lead's email address with the email.verify tool (syntax, free webmail / role / disposable
flags, and whether the domain has a mail server). Nothing is sent to the address; only DNS is asked.

Result on item.data: email_status (valid_mx | no_mx | invalid_syntax | unknown), email_flags (free_webmail, role_account,
disposable) and one enrichment attempt (field email, step dns). A lead without an email is left alone (the missing email
is recorded by the lead's own step). When the check cannot run (setting off, tool failed) the status is `unknown`: it is
never guessed. Setting verify_email_dns (default on)."""

from __future__ import annotations

from aentazo.harness.context import AgentCall
from aentazo.leads.enrich import add_attempts, attempt, ensure_lead_id
from aentazo.platform.flow import FlowItem
from aentazo.queue.jobs import PermanentError, RetryableError
from aentazo.services.fetcher import FetchError

STATUSES = ("valid_mx", "no_mx", "invalid_syntax", "unknown")


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    on = bool(call.setting("verify_email_dns", True))
    counts: dict[str, int] = {}
    for it in items:
        ensure_lead_id(it)
        email = str(it.data.get("email") or "").strip().lower()
        if not email:
            continue
        if not on:
            it.data.setdefault("email_status", "unknown")
            add_attempts(it, attempt("email", "dns", "dns", "skipped", source_url=it.data.get("source_url")))
            continue
        await call.check_cancel()
        try:
            res = await call.tool("email.verify", summary=lambda r: {"status": (r or {}).get("status")}, email=email)
        except (FetchError, RetryableError, PermanentError, ValueError) as exc:
            it.data["email_status"] = it.data.get("email_status") or "unknown"
            add_attempts(it, attempt("email", "dns", "dns", "error", source_url=it.data.get("source_url")))
            await call.log(f"Email check failed for a lead: {exc}", "warn")
            continue
        status = str((res or {}).get("status") or "unknown")
        it.data["email_status"] = status if status in STATUSES else "unknown"
        it.data["email_flags"] = [f for f in ("free_webmail", "role_account", "disposable") if (res or {}).get(f)]
        counts[it.data["email_status"]] = counts.get(it.data["email_status"], 0) + 1
        outcome = "found" if it.data["email_status"] == "valid_mx" else "not_found"
        add_attempts(it, attempt("email", "dns", "dns", outcome, value=it.data["email_status"], source_url=it.data.get("source_url")))
    call.shared["email_checks"] = counts
    await call.log("Email checks: " + (", ".join(f"{k} {v}" for k, v in sorted(counts.items())) or "none needed"))
    return items
