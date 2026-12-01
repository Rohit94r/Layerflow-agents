"""Lead normalisation and cross-source de-duplication (deterministic, no model).

    normalize_email('  Admissions@Alpha.EDU ') -> 'admissions@alpha.edu'
    normalize_phone('020 2567 8900')           -> '+912025678900'   (India default)
    merge_leads([...])                          -> (unique leads, duplicates merged)

Duplicates are found in this order: same email → same domain + phone → same name + city. Leads that share any of
these keys are merged into the first one seen (missing fields filled from the others, every source URL kept)."""

from __future__ import annotations

import hashlib
import re
from typing import Any
from urllib.parse import urlsplit

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,24}")
# Free webmail providers: a lead with such an address is a person's mailbox, not a business contact.
PERSONAL_DOMAINS = frozenset({
    "gmail.com", "googlemail.com", "yahoo.com", "yahoo.co.in", "yahoo.in", "hotmail.com", "outlook.com", "live.com", "msn.com",
    "rediffmail.com", "icloud.com", "me.com", "aol.com", "protonmail.com", "proton.me", "ymail.com", "gmx.com", "mail.com",
})
LEAD_FIELDS = ("lead_id", "name", "company", "email", "phone", "city", "course", "budget", "timeline_days", "source", "source_url",
               "captured_at", "score", "category", "owner", "reason", "score_breakdown", "status", "crm_status")


def clean_text(value: Any) -> str | None:
    if value is None:
        return None
    s = re.sub(r"\s+", " ", str(value)).strip()
    return s or None


def normalize_email(value: Any) -> str | None:
    s = clean_text(value)
    if not s:
        return None
    s = s.lower()
    if s.startswith("mailto:"):
        s = s[7:]
    s = s.split("?", 1)[0].strip().strip(".,;:<>()[]\"'")
    return s if EMAIL_RE.fullmatch(s) else None


def email_domain(email: str | None) -> str | None:
    return email.rsplit("@", 1)[1] if email and "@" in email else None


def is_business_email(email: str | None) -> bool:
    d = email_domain(email)
    return bool(d) and d not in PERSONAL_DOMAINS


def normalize_phone(value: Any, default_cc: str = "91") -> str | None:
    """E.164 (+<country><number>). Indian numbers without a country code get +91; anything implausible is None."""
    s = clean_text(value)
    if not s:
        return None
    if s.lower().startswith("tel:"):
        s = s[4:]
    plus = s.strip().startswith("+")
    digits = re.sub(r"\D", "", s)
    if digits.startswith("00"):
        digits, plus = digits[2:], True
    if plus:
        return f"+{digits}" if 8 <= len(digits) <= 15 else None
    if default_cc == "91":
        if len(digits) == 10 and digits[0] in "6789":
            return f"+91{digits}"
        if len(digits) == 11 and digits.startswith("0"):
            return f"+91{digits[1:]}"
        if len(digits) == 12 and digits.startswith("91"):
            return f"+{digits}"
        return None
    return f"+{default_cc}{digits.lstrip('0')}" if 7 <= len(digits) <= 12 else None


def website_domain(url: Any) -> str | None:
    s = clean_text(url)
    if not s:
        return None
    if "://" not in s:
        s = "https://" + s
    host = (urlsplit(s).hostname or "").lower()
    return host.removeprefix("www.") or None


def normalize_lead(raw: dict[str, Any]) -> dict[str, Any]:
    """Clean one lead dict in place-safe fashion (returns a new dict)."""
    from aentazo.seo.cities import normalise_city

    lead = dict(raw)
    lead["email"] = normalize_email(raw.get("email"))
    lead["phone"] = normalize_phone(raw.get("phone"))
    lead["name"] = clean_text(raw.get("name"))
    lead["company"] = clean_text(raw.get("company")) or lead["name"]
    city = clean_text(raw.get("city"))
    lead["city"] = normalise_city(city) if city else None
    lead["website"] = clean_text(raw.get("website"))
    return lead


def dedupe_keys(lead: dict[str, Any]) -> list[str]:
    keys = []
    if lead.get("email"):
        keys.append(f"email:{lead['email']}")
    domain = website_domain(lead.get("website")) or (email_domain(lead.get("email")) if is_business_email(lead.get("email")) else None)
    if domain and lead.get("phone"):
        keys.append(f"domain_phone:{domain}|{lead['phone']}")
    if lead.get("name") and lead.get("city"):
        keys.append(f"name_city:{lead['name'].lower()}|{lead['city']}")
    return keys


def lead_id(lead: dict[str, Any]) -> str:
    """Stable id from the strongest identity available (email, then phone, then name + city, then the source)."""
    basis = (lead.get("email") or lead.get("phone") or
             (f"{(lead.get('name') or '').lower()}|{lead.get('city') or ''}" if lead.get("name") else None) or lead.get("source_url") or "")
    return "ld_" + hashlib.sha1(str(basis).encode("utf-8")).hexdigest()[:12]


def merge_leads(leads: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    """Merge leads that share an identity key. Returns (unique leads in first-seen order, duplicates merged)."""
    owner: dict[str, int] = {}  # dedupe key -> index in `out`
    out: list[dict[str, Any]] = []
    dupes = 0
    for lead in leads:
        keys = dedupe_keys(lead)
        if not keys:
            if not (lead.get("phone") or lead.get("name")):
                continue  # nothing to contact and nothing to identify: not a lead
            keys = [f"single:{lead.get('phone') or (lead.get('name') or '').lower()}|{lead.get('source_url') or ''}"]
        hit = next((owner[k] for k in keys if k in owner), None)
        if hit is None:
            first = dict(lead)
            first["sources"] = [u for u in [lead.get("source_url")] if u]
            out.append(first)
            idx = len(out) - 1
        else:
            dupes += 1
            idx = hit
            base = out[idx]
            for k, v in lead.items():
                if base.get(k) in (None, "", []) and v not in (None, "", []):
                    base[k] = v
            if lead.get("source_url") and lead["source_url"] not in base["sources"]:
                base["sources"].append(lead["source_url"])
        for k in [*keys, *dedupe_keys(out[idx])]:
            owner.setdefault(k, idx)
    for lead in out:
        lead["lead_id"] = lead_id(lead)
        lead["dedupe_keys"] = dedupe_keys(lead)
    return out, dupes
