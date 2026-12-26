"""Mock model outputs for the lead outreach writers (tests and CI only).

    leadgen_welcome_email      welcome_email_build: an extractive body built only from the facts in the call context
    leadgen_campaign_variants  campaign_build: the requested number of variants built from the sender facts

A lead whose company name contains "adversarial" makes the mock behave like a bad model (invented numbers, a link and a
claim) so the tests can prove the validation falls back to the template."""

from __future__ import annotations

from typing import Any


def welcome_email(c: dict[str, Any]) -> dict[str, Any]:
    lead, sender = c.get("lead") or {}, c.get("sender") or {}
    company = lead.get("company_short") or lead.get("company") or ""
    if "adversarial" in str(company).lower():
        return {"subject": "Join 5000 happy clients today",
                "body": "We are the best-rated team and we guarantee 300% growth in 30 days. See http://evil.example.net/offer now."}
    parts = [f"Thank you for your interest{' in ' + str(lead['course']) if lead.get('course') else ''}."]
    if sender.get("offer"):
        parts.append(f"We offer {sender['offer']}.")
    if c.get("rag_answer"):
        parts.append(str(c["rag_answer"]))
    return {"subject": f"Hello from {sender.get('company') or 'our team'}"[:70], "body": " ".join(parts)}


def campaign_variants(c: dict[str, Any]) -> dict[str, Any]:
    sender = c.get("sender") or {}
    n = max(1, min(3, int(c.get("n") or 2)))
    offer = sender.get("offer") or ""
    if "adversarial" in offer.lower():
        return {"variants": [{"subject": "Save 50% now", "body": "Join 9000 clients. Visit http://evil.example.net today."}] * n}
    angles = ["a short introduction", "the offer first", "a short question"]
    out = []
    for i in range(n):
        body = f"I wanted to share {angles[i]} for {{{{company_name}}}}."
        if offer:
            body += f" {offer}"
        out.append({"subject": f"For {{{{company_name}}}}, note {'ABC'[i]}"[:70], "body": body})
    return {"variants": out}


TASKS = {"leadgen_welcome_email": welcome_email, "leadgen_campaign_variants": campaign_variants}
