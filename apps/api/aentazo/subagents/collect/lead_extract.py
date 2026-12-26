"""lead_extract: business contacts PUBLISHED on public pages, nothing else.

Per fetched page (HTML from page_fetch), in order of reliability:
  1. schema.org JSON-LD organisations (Organization, LocalBusiness, EducationalOrganization, CollegeOrUniversity, School…)
  2. schema.org microdata blocks and listing cards that carry a mailto:/tel: link
  3. the page itself: mailto:/tel: links and visible business emails / phone numbers, named after og:site_name / H1
Each lead: {name, company, email, phone, city, website, source: "public_page", source_url, captured_at, evidence, source_type}.
`evidence` is the sentence (≤ 300 characters) of the page the contact was taken from; `source_type` is directory | search |
maps | website (the discovery step's value wins, else listing cards count as a directory and anything else as a website).
A place from a maps search (item.data.maps) becomes a lead of its own from its published listing (needs a phone).
Normalising and cross-page de-duplication happen later (lead_finder). Setting business_only (default false) drops free-webmail
addresses (gmail, yahoo, …): a business contact is a company mailbox, not a person's private one."""

from __future__ import annotations

import json
import re
from typing import Any

from aentazo.harness.context import AgentCall
from aentazo.leads.normalize import EMAIL_RE, clean_text, is_business_email, normalize_email, normalize_phone
from aentazo.core.db import utcnow
from aentazo.platform.extract import parse_html
from aentazo.platform.flow import FlowItem
from aentazo.queue.jobs import RetryableError
from aentazo.services.fetcher import FetchError

ORG_TYPES = ("Organization", "LocalBusiness", "EducationalOrganization", "CollegeOrUniversity", "School", "HighSchool",
             "ProfessionalService", "Corporation", "EmploymentAgency", "Store", "MedicalOrganization", "Hospital", "NGO")
PHONE_TEXT_RE = re.compile(r"(?<!\d)(?:\+91[\s-]?|0)?[6-9]\d{4}[\s-]?\d{5}(?!\d)|(?<!\d)0\d{2,4}[\s-]\d{6,8}(?!\d)")
IGNORED_EMAILS = re.compile(r"^(noreply|no-reply|donotreply|privacy|abuse|postmaster|webmaster)@", re.I)


def _types(node: dict[str, Any]) -> list[str]:
    t = node.get("@type")
    return [str(x) for x in t] if isinstance(t, list) else [str(t)] if t else []


def _walk(node: Any) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if isinstance(node, list):
        for n in node:
            out += _walk(n)
    elif isinstance(node, dict):
        if isinstance(node.get("@graph"), list):
            out += _walk(node["@graph"])
        if any(t in ORG_TYPES for t in _types(node)):
            out.append(node)
        for key in ("itemListElement", "item", "subOrganization", "department", "member"):
            if key in node:
                out += _walk(node[key])
    return out


def _locality(address: Any) -> str | None:
    if isinstance(address, list):
        for a in address:
            v = _locality(a)
            if v:
                return v
        return None
    if isinstance(address, dict):
        return clean_text(address.get("addressLocality") or address.get("addressRegion"))
    return None


def _first(value: Any) -> Any:
    return value[0] if isinstance(value, list) and value else value


def _prop(block: Any, name: str) -> str | None:
    """schema.org microdata property inside a block (content / href / text)."""
    vals = block.xpath(f".//*[@itemprop='{name}']")
    if not vals:
        return None
    v = vals[0]
    return clean_text(v.get("content") or v.get("href") or v.text_content())


def _lead(name: Any, email: Any, phone: Any, city: Any, website: Any, url: str, at: str, how: str) -> dict[str, Any] | None:
    e = normalize_email(_first(email))
    if e and IGNORED_EMAILS.match(e):
        e = None
    p = normalize_phone(_first(phone))
    if not e and not p:
        return None
    n = clean_text(_first(name))
    return {"name": n, "company": n, "email": e, "phone": p, "city": clean_text(_first(city)), "website": clean_text(_first(website)),
            "source": "public_page", "source_url": url, "captured_at": at, "found_by": how}


EVIDENCE_MAX = 300
_PHONE_SPAN_RE = re.compile(r"\+?\d[\d\s().-]{6,}\d")


def visible_text(html: str) -> str:
    tree = parse_html(html)
    for bad in tree.xpath("//head|//script|//style|//noscript"):
        bad.drop_tree()
    return re.sub(r"\s+", " ", " ".join(tree.itertext())).strip()


def snippet(text: str, needles: list[str], limit: int = EVIDENCE_MAX) -> str | None:
    """The sentence of `text` that contains the first needle found (a published email or phone), ≤ limit characters."""
    pos, size = -1, 0
    for n in needles:
        if n and (i := text.lower().find(n.lower())) >= 0:
            pos, size = i, len(n)
            break
    if pos < 0:
        return None
    start = max(text.rfind(c, 0, pos) for c in (". ", "! ", "? ", "\n")) + 1
    start = max(start, pos - limit // 2)
    ends = [i for i in (text.find(c, pos + size) for c in (". ", "! ", "? ", "\n")) if i >= 0]
    end = min(ends) + 1 if ends else len(text)
    end = min(end, pos + size + limit // 2)
    return text[start:end].strip()[:limit] or None


def _phone_needle(text: str, phone: str | None) -> str | None:
    """The phone exactly as the page writes it (matched on its last 10 digits)."""
    tail = re.sub(r"\D", "", phone or "")[-10:]
    if not tail:
        return None
    for m in _PHONE_SPAN_RE.finditer(text):
        if re.sub(r"\D", "", m.group(0)).endswith(tail):
            return m.group(0)
    return None


def _evidence(lead: dict[str, Any], text: str, block: str | None) -> str:
    needles = [lead.get("email") or ""]
    if lead.get("phone"):
        needles.append(_phone_needle(text, lead["phone"]) or "")
    hit = snippet(text, needles)
    if hit:
        return hit
    if block:
        contact = ", ".join(p for p in (lead.get("email"), lead.get("phone")) if p)
        return f"{block[:EVIDENCE_MAX - len(contact) - 4]} ({contact})"
    parts = [p for p in (lead.get("name"), lead.get("email"), lead.get("phone")) if p]
    return f"Published in this page's structured data: {', '.join(parts)}"[:EVIDENCE_MAX]


def extract_leads(html: str, url: str, *, at: str | None = None, source_type: str | None = None) -> list[dict[str, Any]]:
    """Every published business contact on one page (deterministic), each with the sentence it came from."""
    at = at or utcnow().isoformat()
    tree = parse_html(html)
    page_text = visible_text(html)
    leads: list[dict[str, Any]] = []

    for script in tree.xpath("//script[@type='application/ld+json']"):
        try:
            data = json.loads(script.text_content() or "null")
        except ValueError:
            continue
        for org in _walk(data):
            lead = _lead(org.get("name"), org.get("email"), org.get("telephone"), _locality(org.get("address")), org.get("url"), url, at,
                         "json-ld")
            if lead:
                leads.append(lead)

    blocks = tree.xpath("//*[@itemtype and (contains(@itemtype,'Organization') or contains(@itemtype,'LocalBusiness') or "
                        "contains(@itemtype,'School') or contains(@itemtype,'College'))]")
    blocks += tree.xpath("//*[contains(concat(' ', normalize-space(@class), ' '), ' listing ') or "
                         "contains(concat(' ', normalize-space(@class), ' '), ' business ') or "
                         "contains(concat(' ', normalize-space(@class), ' '), ' org-card ')]"
                         "[.//a[starts-with(@href,'mailto:') or starts-with(@href,'tel:')]]")
    for block in blocks:
        mails = block.xpath(".//a[starts-with(@href,'mailto:')]/@href")
        tels = block.xpath(".//a[starts-with(@href,'tel:')]/@href")
        heads = block.xpath(".//h1|.//h2|.//h3|.//h4|.//strong")
        links = block.xpath(".//a[starts-with(@href,'http')]/@href")
        mail = _prop(block, "email") or (mails[0] if mails else None)
        tel = _prop(block, "telephone") or (tels[0] if tels else None)
        name = _prop(block, "name") or (clean_text(heads[0].text_content()) if heads else None)
        site = _prop(block, "url") or (links[0] if links else None)
        lead = _lead(name, mail, tel, _prop(block, "addressLocality"), site, url, at, "listing")
        if lead:
            lead["_block"] = re.sub(r"\s+", " ", " ".join(block.itertext())).strip()
            leads.append(lead)

    if not leads:
        og_name = tree.xpath("//meta[@property='og:site_name']/@content")
        h1 = tree.xpath("//h1")
        titles = tree.xpath("//title")
        name = (clean_text(og_name[0]) if og_name else None) or (clean_text(h1[0].text_content()) if h1 else None) or (
            clean_text(titles[0].text_content()) if titles else None)
        localities = tree.xpath("//*[@itemprop='addressLocality']")
        locality = clean_text(localities[0].text_content()) if localities else None
        mails = list(tree.xpath("//a[starts-with(@href,'mailto:')]/@href"))
        tels = list(tree.xpath("//a[starts-with(@href,'tel:')]/@href"))
        for bad in tree.xpath("//script|//style|//noscript"):
            bad.drop_tree()
        text = tree.text_content() or ""
        mails += EMAIL_RE.findall(text)
        tels += PHONE_TEXT_RE.findall(text)
        email = next((m for m in (normalize_email(x) for x in mails) if m and not IGNORED_EMAILS.match(m)), None)
        phone = next((p for p in (normalize_phone(x) for x in tels) if p), None)
        lead = _lead(name, email, phone, locality, None, url, at, "page")
        if lead:
            leads.append(lead)

    seen: set[tuple[Any, Any]] = set()
    unique = []
    for lead in leads:
        key = (lead["email"], lead["phone"])
        if key in seen:
            continue
        seen.add(key)
        lead["evidence"] = _evidence(lead, page_text, lead.pop("_block", None))
        lead["source_type"] = source_type or ("directory" if lead["found_by"] == "listing" else "website")
        unique.append(lead)
    return unique


def maps_lead(place: dict[str, Any], source_url: str | None, at: str | None = None) -> dict[str, Any] | None:
    """A lead from a maps-search place's own published listing (name, phone, website). A listing without a phone has no
    contact to keep (its website page is read for one instead)."""
    phone = normalize_phone(place.get("phone"))
    if not phone:
        return None
    name = clean_text(place.get("name"))
    where = ", ".join(p for p in (name, clean_text(place.get("address")), clean_text(place.get("category"))) if p)
    return {"name": name, "company": name, "email": None, "phone": phone, "city": None, "website": clean_text(place.get("website")),
            "source": "public_page", "source_url": source_url or place.get("maps_url"), "captured_at": at or utcnow().isoformat(),
            "found_by": "listing", "source_type": "maps", "maps_url": clean_text(place.get("maps_url")),
            "industry": clean_text(place.get("category")), "evidence": f"Maps listing: {where}"[:EVIDENCE_MAX]}


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    cache = call.scratch.setdefault("html", {})
    business_only = bool(call.setting("business_only", False))
    out: list[FlowItem] = []
    pages = with_leads = dropped_personal = 0
    for it in items:
        place = it.data.get("maps") if isinstance(it.data.get("maps"), dict) else None
        if place and (ml := maps_lead(place, it.url)):
            if it.data.get("source_id"):
                ml["source_id"] = it.data["source_id"]
            if it.data.get("query"):
                ml["source_query"] = it.data["query"]
            out.append(FlowItem(title=ml["name"] or ml["phone"], url=it.url or ml["source_url"], data=ml))
        if not it.url or it.data.get("fetched") is False or it.data.get("passthrough"):
            continue
        html = cache.get(it.url) or cache.get(it.data.get("final_url") or "")
        if html is None:
            try:
                res = await call.tool("web.fetch", summary=lambda r: {"status": r.status}, url=it.url, robots=True)
            except (FetchError, RetryableError) as exc:
                await call.log(f"Could not read {it.url}: {exc}", "warn")
                continue
            html = res.text
        pages += 1
        stype = it.data.get("source_type") or ("search" if it.data.get("source") == "search" else None)
        found = extract_leads(html, it.url, source_type="maps" if place else stype)
        for lead in found:
            if place:
                lead.setdefault("maps_url", None)
                lead["maps_url"] = lead["maps_url"] or clean_text(place.get("maps_url"))
                lead["industry"] = clean_text(place.get("category"))
                lead["phone"] = lead["phone"] or normalize_phone(place.get("phone"))  # same business: lets de-duplication join them
                lead["website"] = lead.get("website") or clean_text(place.get("website")) or it.url
            if it.data.get("found_on") and it.data["found_on"] != it.url:
                lead["found_on"] = it.data["found_on"]
            if it.data.get("source_id"):
                lead["source_id"] = it.data["source_id"]
            if it.data.get("query"):
                lead["source_query"] = it.data["query"]
            if business_only and lead["email"] and not is_business_email(lead["email"]):
                dropped_personal += 1
                lead["evidence"] = str(lead.get("evidence") or "").replace(lead["email"], "[personal webmail not kept]")
                lead["email"] = None
                if not lead["phone"]:
                    continue
            out.append(FlowItem(title=lead["name"] or lead["email"] or lead["phone"] or it.url, url=it.url, data=lead))
        if found:
            with_leads += 1
    await call.log(f"{len(out)} contact(s) on {with_leads} of {pages} page(s)"
                   + (f"; {dropped_personal} personal webmail address(es) dropped" if dropped_personal else ""))
    return out
