"""Enrichment helpers (deterministic, no network, no model): the waterfall's attempt log, missing-fact bookkeeping and
the published company facts a website states about itself.

Waterfall per field: the lead's own source → its own website (step "website") → directory / maps listing (step "maps"
or "directory") → a configured provider (none yet: recorded as "skipped"). A value from an earlier, more direct step is
never overwritten; a fact that is not found stays empty and is listed in `missing_fields`. Nothing is guessed.

An attempt is {field, step, provider, outcome, value, source_url, at}; step: website | directory | maps | provider | dns;
outcome: found | not_found | skipped | error."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any
from urllib.parse import urljoin, urlsplit

from aentazo.core.db import utcnow
from aentazo.leads.normalize import clean_text, lead_id, normalize_email, normalize_lead
from aentazo.platform.extract import parse_html
from aentazo.platform.flow import FlowItem

TARGET_FIELDS = ("email", "phone", "website", "industry", "company_size", "linkedin_url", "maps_url", "city")
STEPS = ("website", "directory", "maps", "provider", "dns")
OUTCOMES = ("found", "not_found", "skipped", "error")
IGNORED_EMAILS = re.compile(r"^(noreply|no-reply|donotreply|privacy|abuse|postmaster|webmaster)@", re.I)
LINKEDIN_COMPANY_RE = re.compile(r"https?://(?:[a-z]{2,3}\.)?linkedin\.com/(?:company|school)/[A-Za-z0-9_%.\-]+/?", re.I)
ORG_HINTS = ("Organization", "Business", "Corporation", "Store", "Agency", "Service", "School", "College", "University", "Clinic",
             "Hospital", "Restaurant", "Company", "NGO")
LEGAL_WORDS = {"pvt", "ltd", "private", "limited", "llc", "llp", "inc", "corp", "co", "gmbh", "sa", "the", "and"}
# Pages read after the home page, in this priority order.
CONTACT_PATHS = ("/contact", "/contact-us", "/about", "/about-us", "/team", "/our-team", "/leadership", "/management", "/people",
                 "/staff")


# ---------------------------------------------------------------- attempts
def attempt(field: str, step: str, provider: str, outcome: str, value: Any = None, source_url: str | None = None,
            at: str | None = None) -> dict[str, Any]:
    assert step in STEPS and outcome in OUTCOMES, (step, outcome)
    v = None if value in (None, "", []) else str(value)[:300]
    return {"field": field, "step": step, "provider": provider, "outcome": outcome, "value": v, "source_url": source_url,
            "at": at or utcnow().isoformat()}


def attempt_id(lead: str, field: str, step: str) -> str:
    """Stable per (lead, field, step): a re-run updates the same log row instead of adding a duplicate."""
    return "att_" + hashlib.sha1(f"{lead}|{field}|{step}".encode()).hexdigest()[:14]


def add_attempts(item: FlowItem, *attempts: dict[str, Any]) -> None:
    """Append to item.data.enrichment_attempts; a newer attempt for the same (field, step) replaces the older one."""
    keyed = {(a.get("field"), a.get("step")): a for a in (item.data.get("enrichment_attempts") or []) if isinstance(a, dict)}
    for a in attempts:
        keyed[(a["field"], a["step"])] = a
    item.data["enrichment_attempts"] = list(keyed.values())


def ensure_lead_id(item: FlowItem) -> str:
    """The lead's stable id, assigned BEFORE any enrichment (an email found later must not change it). Same rule as
    the Lead Scorer, which keeps an id it is given. aentazo.leads.normalize.lead_id itself is unchanged."""
    d = item.data
    if d.get("lead_id"):
        return str(d["lead_id"])
    basis = normalize_lead({"name": d.get("name") or (item.title if item.title not in ("Webhook submission", "API input", "Input") else None),
                            "company": d.get("company"), "email": d.get("email"), "phone": d.get("phone"), "city": d.get("city"),
                            "website": d.get("website")})
    basis["source_url"] = d.get("source_url") or item.url
    d["lead_id"] = lead_id(basis)
    return d["lead_id"]


def is_empty(value: Any) -> bool:
    return value in (None, "", [], {})


def missing_fields(data: dict[str, Any]) -> list[str]:
    return [f for f in TARGET_FIELDS if is_empty(data.get(f))]


def fill(data: dict[str, Any], field: str, value: Any) -> bool:
    """Set data[field] only when it is empty (never overwrite a value from a more direct source)."""
    if is_empty(value) or not is_empty(data.get(field)):
        return False
    data[field] = value
    return True


# ---------------------------------------------------------------- company facts from a page
def _types(node: dict[str, Any]) -> list[str]:
    t = node.get("@type")
    return [str(x) for x in t] if isinstance(t, list) else [str(t)] if t else []


def _orgs(node: Any) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if isinstance(node, list):
        for n in node:
            out += _orgs(n)
    elif isinstance(node, dict):
        if isinstance(node.get("@graph"), list):
            out += _orgs(node["@graph"])
        if any(h in t for t in _types(node) for h in ORG_HINTS):
            out.append(node)
    return out


def _first(value: Any) -> Any:
    return value[0] if isinstance(value, list) and value else value


def _num(v: Any) -> str:
    try:
        return str(int(float(str(v).replace(",", ""))))
    except ValueError:
        return str(v)


def employees_text(value: Any) -> str | None:
    """schema.org numberOfEmployees (a number, or a QuantitativeValue with value or min/max) as text: "50" / "11-50"."""
    value = _first(value)
    if isinstance(value, dict):
        lo, hi, v = value.get("minValue"), value.get("maxValue"), value.get("value")
        if lo not in (None, "") and hi not in (None, ""):
            return f"{_num(lo)}-{_num(hi)}"
        value = v
    if value in (None, "", True, False):
        return None
    try:
        n = float(str(value).replace(",", "").strip())
    except ValueError:
        t = clean_text(value)
        return t if t and re.fullmatch(r"[0-9][0-9,\- +]*", t) else None
    return str(int(n)) if n >= 1 and n == int(n) else None


def linkedin_company(urls: Any) -> str | None:
    """A LinkedIn COMPANY or school page only; personal profiles (/in/…, /pub/…) are never kept."""
    for u in urls if isinstance(urls, list) else [urls]:
        m = LINKEDIN_COMPANY_RE.match(str(u or "").strip())
        if m:
            return m.group(0).rstrip("/")
    return None


def parse_company_facts(html: str) -> dict[str, Any]:
    """What a company's page says about itself: industry, company_size, linkedin_url, email, phone, city, name.
    Only published values; absent facts are simply missing from the result. Business/role contacts only."""
    tree = parse_html(html)
    facts: dict[str, Any] = {}
    for script in tree.xpath("//script[@type='application/ld+json']"):
        try:
            data = json.loads(script.text_content() or "null")
        except ValueError:
            continue
        for org in _orgs(data):
            ind = _first(org.get("industry")) or _first(org.get("additionalType"))
            if isinstance(ind, str) and not ind.startswith("http"):
                facts.setdefault("industry", clean_text(ind))
            if size := employees_text(org.get("numberOfEmployees")):
                facts.setdefault("company_size", size)
            if li := linkedin_company(org.get("sameAs")):
                facts.setdefault("linkedin_url", li)
            mail = normalize_email(_first(org.get("email")))
            if mail and not IGNORED_EMAILS.match(mail):
                facts.setdefault("email", mail)
            if tel := clean_text(_first(org.get("telephone"))):
                facts.setdefault("phone", tel)
            addr = _first(org.get("address"))
            if isinstance(addr, dict) and addr.get("addressLocality"):
                facts.setdefault("city", clean_text(addr["addressLocality"]))
            if org.get("name"):
                facts.setdefault("name", clean_text(_first(org.get("name"))))
    if "linkedin_url" not in facts and (li := linkedin_company(list(tree.xpath("//a[contains(@href,'linkedin.com')]/@href")))):
        facts["linkedin_url"] = li
    if "email" not in facts:
        for href in tree.xpath("//a[starts-with(@href,'mailto:')]/@href"):
            mail = normalize_email(href)
            if mail and not IGNORED_EMAILS.match(mail):
                facts["email"] = mail
                break
    if "phone" not in facts:
        for href in tree.xpath("//a[starts-with(@href,'tel:')]/@href"):
            if tel := clean_text(href[4:]):
                facts["phone"] = tel
                break
    return {k: v for k, v in facts.items() if v}


def contact_links(html: str, base_url: str, limit: int = 3) -> list[str]:
    """Same-site contact-type pages linked from a page, in priority order (/contact, /contact-us, /about, /about-us,
    /team, /our-team, /leadership, /management, /people, /staff), de-duplicated, at most `limit`."""
    host = (urlsplit(base_url).hostname or "").lower().removeprefix("www.")
    found: dict[int, str] = {}
    for a in parse_html(html).xpath("//a[@href]"):
        href = (a.get("href") or "").strip()
        if not href or href.startswith(("mailto:", "tel:", "#", "javascript:")):
            continue
        url = urljoin(base_url, href).split("#")[0].split("?")[0]
        p = urlsplit(url)
        if p.scheme not in ("http", "https") or (p.hostname or "").lower().removeprefix("www.") != host:
            continue
        path = p.path.rstrip("/").lower()
        if path in CONTACT_PATHS:
            found.setdefault(CONTACT_PATHS.index(path), url)
    return [found[i] for i in sorted(found)][: max(0, limit)]


def company_tokens(name: Any) -> list[str]:
    s = re.sub(r"[^a-z0-9 ]+", " ", str(name or "").lower().replace("&", " and "))
    return [t for t in s.split() if t and t not in LEGAL_WORDS]


def same_company(a: Any, b: Any) -> bool:
    """Deterministic name match for a maps result: equal tokens, or the shorter name's tokens (≥ 2) all in the longer."""
    ta, tb = company_tokens(a), company_tokens(b)
    if not ta or not tb:
        return False
    if ta == tb:
        return True
    short, long_ = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
    return len(short) >= 2 and set(short) <= set(long_)
