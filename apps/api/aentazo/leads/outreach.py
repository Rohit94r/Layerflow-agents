"""Outreach helpers (deterministic, no model): who may be contacted, the templates, placeholder rendering and the
validation of any text a model wrote.

    eligibility(lead, categories)           -> None | reason it must not be contacted
    template_email(lead, sender)            -> (subject, body paragraph(s)) from the lead's own known fields only
    assemble_email(lead, body, sender)      -> greeting + body + call to action + signature + opt-out line (always)
    validate_email_text(subject, body, ...) -> list of problems (invented numbers / URLs / claims / names, length)
    campaign_variants_template(sender, n)   -> A/B variants with {{first_name}} / {{company_name}} placeholders

A model only ever writes the body paragraph(s). The greeting, the call to action, the signature and the opt-out line are
added by code, and a model text that adds a number, a URL, an email address or a claim that is not in the lead's fields or
the sender settings is rejected (the template is used instead). Nothing here invents a name: without a first name the
greeting is the neutral "Hello,"."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from aentazo.services.text import numbers_in

SUBJECT_MAX = 70
BODY_MIN = 20
BODY_MAX = 900
CATEGORY_RANK = {"hot": 3, "warm": 2, "cold": 1}
BAD_EMAIL_STATUS = ("invalid_syntax", "no_mx")
PLACEHOLDERS = ("{{first_name}}", "{{company_name}}")
PLACEHOLDER_RE = re.compile(r"\{\{\s*([^{}]*?)\s*\}\}")
GREETING_RE = re.compile(r"^\s*(hi|hello|hey|dear|good (morning|afternoon|evening))\b", re.I)
SIGN_OFF_RE = re.compile(r"\b(unsubscribe|opt[- ]?out|best regards|kind regards|regards,|sincerely)\b", re.I)
# A token that looks like a web address or an email: anything with a dotted domain ending in letters.
ADDRESS_RE = re.compile(r"(?:https?://\S+|www\.\S+|[\w.+-]+@[\w-]+(?:\.[\w-]+)+|\b[a-z0-9][a-z0-9-]*(?:\.[a-z0-9-]+)*\.[a-z]{2,24}\b)", re.I)
# Words that make a promise or a factual claim about results, prices or recognition. They may appear only when the
# lead's fields or the sender's own settings (offer, call to action) already say them.
CLAIM_WORDS = ("guarantee", "guaranteed", "award-winning", "award winning", "#1", "number one", "best-in-class", "market leader",
               "risk-free", "risk free", "no obligation", "discount", "% off", "free trial", "free of charge", "proven", "certified",
               "trusted by", "clients like", "customers like", "roi", "double your", "triple your", "limited time")


def opt_out_line(sender_company: str | None = None) -> str:
    who = f" from {sender_company}" if sender_company else ""
    return f'If you would rather not hear from us{who}, reply with "unsubscribe" and we will not contact you again.'


@dataclass(frozen=True)
class Sender:
    name: str = ""
    email: str = ""
    company: str = ""
    offer: str = ""
    tone: str = "professional"
    cta: str = ""

    @classmethod
    def from_settings(cls, setting) -> Sender:
        def s(key: str, default: str = "") -> str:
            return " ".join(str(setting(key, default) or default).split())

        tone = s("tone", "professional")
        return cls(name=s("sender_name"), email=s("sender_email"), company=s("sender_company"), offer=s("offer"),
                   tone=tone if tone in ("friendly", "professional", "direct") else "professional", cta=s("cta"))

    def facts_text(self) -> str:
        return " ".join(x for x in (self.name, self.email, self.company, self.offer, self.cta) if x)

    @property
    def sign(self) -> str:
        return "\n".join(x for x in (self.name, self.company) if x)


# ------------------------------------------------------------------------------------------------ lead helpers
def first_name(d: dict[str, Any]) -> str:
    return " ".join(str(d.get("first_name") or "").split())


def company_label(d: dict[str, Any]) -> str:
    return " ".join(str(d.get("company_short") or d.get("company") or "").split())


def greeting(d: dict[str, Any]) -> str:
    fn = first_name(d)
    return f"Hi {fn}," if fn else "Hello,"


def eligibility(d: dict[str, Any], categories: list[str] | tuple[str, ...]) -> str | None:
    """Why this lead must not receive outreach, or None when it may. Inbound enquiries (they wrote to us) are welcomed
    whatever their category; everything else needs a category chosen in the settings."""
    email = str(d.get("email") or "").strip()
    if not email or "@" not in email:
        return "no_email"
    if str(d.get("email_status") or "") in BAD_EMAIL_STATUS:
        return "email_unverified"
    if "disposable" in (d.get("email_flags") or []):
        return "disposable_email"
    if str(d.get("outreach_status") or "").strip():
        return "already_contacted"
    if str(d.get("status") or "open") != "open":
        return "not_open"
    if d.get("consent_basis") != "inbound_enquiry" and str(d.get("category") or "") not in set(categories):
        return "category"
    return None


def facts_text(d: dict[str, Any], sender: Sender, rag_answer: str = "") -> str:
    """Every string a model may legitimately repeat: the lead's own known fields + the sender settings (+ the grounded answer)."""
    keys = ("name", "first_name", "company", "company_short", "website", "city", "course", "industry", "company_size", "message",
            "source", "budget", "timeline_days", "email", "phone", "icebreaker")
    parts = [str(d.get(k)) for k in keys if d.get(k) not in (None, "", [])]
    return " ".join([*parts, sender.facts_text(), rag_answer])


# ------------------------------------------------------------------------------------------------ validation
def _addresses(text: str) -> set[str]:
    return {a.lower().rstrip(".,;:!?)\"'") for a in ADDRESS_RE.findall(text or "")}


def validate_text(text: str, facts: str, *, subject: bool = False) -> list[str]:
    """Problems with a model-written snippet: numbers, addresses and claims must come from `facts`."""
    problems: list[str] = []
    extra_numbers = numbers_in(text, significant_only=False) - numbers_in(facts, significant_only=False)
    if extra_numbers:
        problems.append(f"remove the numbers that are not in the lead's fields or the sender settings: {', '.join(sorted(extra_numbers))}")
    known = _addresses(facts)
    extra_addr = sorted(a for a in _addresses(text) if a not in known and not any(a in k or k in a for k in known))
    if extra_addr:
        problems.append(f"remove the web or email addresses that are not given: {', '.join(extra_addr)}")
    low, fl = (text or "").lower(), (facts or "").lower()
    claims = sorted(w for w in CLAIM_WORDS if w in low and w not in fl)
    if claims:
        problems.append(f"remove the claims that are not in the given facts: {', '.join(claims)}")
    if PLACEHOLDER_RE.search(text or ""):
        problems.append("do not use {{placeholders}} in a single email")
    if subject and len(text) > SUBJECT_MAX:
        problems.append(f"the subject must be at most {SUBJECT_MAX} characters")
    return problems


def validate_email_text(subject: str, body: str, facts: str) -> list[str]:
    problems = validate_text(subject, facts, subject=True)
    problems += validate_text(body, facts)
    if not subject.strip():
        problems.append("the subject is empty")
    if not (BODY_MIN <= len(body.strip()) <= BODY_MAX):
        problems.append(f"the body must be {BODY_MIN}-{BODY_MAX} characters")
    if GREETING_RE.search(body or ""):
        problems.append("do not write a greeting: it is added for you (the name is only used when it is known)")
    if SIGN_OFF_RE.search(body or ""):
        problems.append("do not write a sign-off or an unsubscribe line: they are added for you")
    return list(dict.fromkeys(problems))


def validate_variant_text(subject: str, body: str, facts: str) -> list[str]:
    """Campaign copy: like an email, but only the two supported placeholders are allowed (and no greeting: it is added)."""
    probs = [p for p in validate_email_text(subject, body, facts) if "placeholders" not in p]
    bad = sorted({m for m in PLACEHOLDER_RE.findall(f"{subject} {body}") if "{{" + m + "}}" not in PLACEHOLDERS})
    if bad:
        probs.append(f"only {{{{first_name}}}} and {{{{company_name}}}} may be used as placeholders, not {', '.join(bad)}")
    return list(dict.fromkeys(probs))


# ------------------------------------------------------------------------------------------------ templates
def clip(text: str, n: int) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def template_email(d: dict[str, Any], sender: Sender, rag_answer: str = "") -> tuple[str, str]:
    """(subject, body) from the lead's known fields only. A missing field is left out, never guessed."""
    company = company_label(d)
    interest = " ".join(str(d.get("course") or "").split())
    subject = clip(f"Thanks for getting in touch, {company}" if company else "Thanks for getting in touch", SUBJECT_MAX)
    lines = []
    if str(d.get("consent_basis")) == "inbound_enquiry":
        lines.append(f"Thank you for your enquiry{' about ' + interest if interest else ''}"
                     f"{' on behalf of ' + company if company else ''}. We have received it.")
    else:
        if d.get("icebreaker"):
            lines.append(str(d["icebreaker"]).strip())
        lines.append(f"I found {company or 'your business'} listed publicly and wanted to introduce "
                     f"{sender.company or sender.name or 'ourselves'}.")
    if sender.offer:
        lines.append(f"What we offer: {sender.offer}")
    if rag_answer:
        lines.append(clip(rag_answer, 500))
    return subject, "\n\n".join(lines)


def assemble_email(d: dict[str, Any], body: str, sender: Sender) -> str:
    parts = [greeting(d), body.strip()]
    if sender.cta:
        parts.append(sender.cta)
    if sender.sign:
        parts.append(sender.sign)
    parts.append(opt_out_line(sender.company))
    return "\n\n".join(parts)


def message_id(lead_id: str, kind: str) -> str:
    import hashlib

    return "msg_" + hashlib.sha1(f"{lead_id}|{kind}".encode()).hexdigest()[:12]


# ------------------------------------------------------------------------------------------------ campaigns
def campaign_variants_template(sender: Sender, n: int) -> list[dict[str, str]]:
    """Deterministic A/B variants (Instantly style placeholders). Variant B opens with the benefit, C is the shortest."""
    offer = sender.offer
    who = sender.company or sender.name or "us"
    base = [
        {"subject": clip(f"A quick note for {{{{company_name}}}} from {who}", SUBJECT_MAX),
         "body": "\n\n".join(x for x in (f"I came across {{{{company_name}}}} on a public listing and wanted to introduce {who}.",
                                         f"What we offer: {offer}" if offer else "") if x)},
        {"subject": clip(f"{{{{company_name}}}} and {who}", SUBJECT_MAX),
         "body": "\n\n".join(x for x in (f"{offer}" if offer else f"{who} works with businesses like {{{{company_name}}}}.",
                                         "Would it be useful to talk?") if x)},
        {"subject": clip("Short question", SUBJECT_MAX),
         "body": f"Is this relevant for {{{{company_name}}}}? {offer}".strip()},
    ]
    return base[: max(1, min(3, n))]


def campaign_body(body: str, sender: Sender) -> str:
    parts = ["Hi {{first_name}},", body.strip()]
    if sender.cta:
        parts.append(sender.cta)
    if sender.sign:
        parts.append(sender.sign)
    parts.append(opt_out_line(sender.company))
    return "\n\n".join(parts)


def campaign_lead(d: dict[str, Any]) -> dict[str, Any]:
    """The Instantly lead row. A lead without a first name gets the neutral word 'there' ("Hi there,"), never a guess."""
    out: dict[str, Any] = {"email": str(d.get("email") or "").strip().lower(), "first_name": first_name(d) or "there",
                           "company_name": company_label(d) or "your company"}
    if d.get("website"):
        out["website"] = str(d["website"])
    return out


def campaign_id_for(name: str, lead_ids: list[str]) -> str:
    import hashlib

    return "cmp_" + hashlib.sha1((name + "|" + ",".join(sorted(lead_ids))).encode()).hexdigest()[:12]


# ------------------------------------------------------------------------------------------------ proposals
def proposal_tokens(d: dict[str, Any], sender: Sender) -> dict[str, str]:
    tokens = {"Client.Company": " ".join(str(d.get("company") or d.get("company_short") or "").split()),
              "Client.FirstName": first_name(d), "Sender.Name": sender.name, "Offer": sender.offer}
    return {k: v for k, v in tokens.items() if v}


# ------------------------------------------------------------------------------------------------ shared by the agents
def categories_from(setting, key: str = "outreach_categories", default: tuple[str, ...] = ("hot", "warm")) -> list[str]:
    return [str(c) for c in (setting(key, list(default)) or list(default))]


def eligible_for(setting, d: dict[str, Any]) -> bool:
    """True when this lead may receive outreach now. The Outreach Composer's own step decides once and stores
    `outreach_eligible`; a sub-agent run on its own (tests) decides from the same rules."""
    if "outreach_eligible" in d:
        return bool(d["outreach_eligible"])
    return eligibility(d, categories_from(setting)) is None


def connection_of(setting, key: str) -> str:
    """The first connection id configured under `key` ('' when none)."""
    v = setting(key, [])
    if isinstance(v, str):
        return v.strip()
    return str(next((c for c in v or [] if c), ""))


# ------------------------------------------------------------------------------------------------ Instantly HTML + follow-ups
def html_body(text: str) -> str:
    """Instantly drops text outside tags: every paragraph becomes a <p> block ({{placeholders}} are kept as they are)."""
    import html

    paras = [p.strip() for p in re.split(r"\n\s*\n", text or "") if p.strip()]
    return "".join("<p>" + html.escape(p, quote=False).replace("\n", "<br>") + "</p>" for p in paras)


def followup_steps(sender: Sender, steps: int) -> list[dict[str, Any]]:
    """Optional follow-up steps after the A/B first email: a bump (3 days later) and a breakup (4 days after that). Fixed
    wording from the sender settings only; each one carries the opt-out line."""
    who = sender.company or sender.name or "us"
    bump = f"Just following up on my last note to {{{{company_name}}}}. " + (f"{sender.offer} " if sender.offer else "") + "Would it be useful to talk?"
    breakup = f"I will assume the timing is not right for {{{{company_name}}}} and will not write again. If that changes, just reply to this email."
    base = [("bump", 3, bump), ("breakup", 4, breakup)]
    out = []
    for label, delay, text in base[: max(0, min(2, steps - 1))]:
        out.append({"label": label, "delay_days": delay, "subject": clip(f"Following up, from {who}", SUBJECT_MAX),
                    "text": campaign_body(text, sender)})
    return out
