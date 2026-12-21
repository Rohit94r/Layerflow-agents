"""Deliverability risk of a lead's email, from fixed rules (no network, no model).

    none    no email
    high    invalid syntax, the domain has no mail server, or a disposable domain: never send
    medium  the check could not run (unknown), a role mailbox (info@, sales@) or a free webmail address
    low     the domain has a mail server and it is a company mailbox of a person or team

`valid_mx` only means the domain can receive mail, never that the mailbox exists (no SMTP probing)."""

from __future__ import annotations

from typing import Any


def email_risk(lead: dict[str, Any]) -> tuple[str, list[str]]:
    email = str(lead.get("email") or "").strip()
    if not email:
        return "none", []
    status = str(lead.get("email_status") or "unknown")
    flags = [str(f) for f in lead.get("email_flags") or []]
    why: list[str] = []
    if status in ("invalid_syntax", "no_mx"):
        return "high", [f"email {status.replace('_', ' ')}"]
    if "disposable" in flags:
        return "high", ["disposable domain"]
    if status != "valid_mx":
        why.append("email not checked yet")
    if "role_account" in flags:
        why.append("role mailbox")
    if "free_webmail" in flags:
        why.append("free webmail")
    return ("medium" if why else "low"), why
