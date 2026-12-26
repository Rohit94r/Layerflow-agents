"""Deterministic lead scoring and routing. The same lead always gets the same score, category, breakdown and owner;
a model may only phrase the reason afterwards (reason_write) and can never change them.

    rule                                     points
    budget stated ≥ threshold                 +25
    timeline within 30 days                   +20
    city in the service area                  +15
    course matches an active programme        +15
    business email domain                     +10
    high-intent source (apply form, callback) +15
    industry matches the industries you sell to +20   (prospecting: set "Industries you sell to")
    email checked: the domain has a mail server +10
    phone published                             +5
    own website                                 +5
    public buying-intent signal (high / medium) +20 / +10
    established listing (rating ≥ 4, ≥ 20 reviews) +5
    duplicate open lead                       −30
    → clamped to 0–100;  hot ≥ 70 · warm 40–69 · cold < 40
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any

from aentazo.leads.normalize import is_business_email

POINTS = {"budget": 25, "timeline": 20, "city": 15, "course": 15, "business_email": 10, "high_intent": 15, "duplicate": -30,
          "icp_industry": 20, "verified_email": 10, "phone": 5, "website": 5, "intent_high": 20, "intent_medium": 10, "established": 5}
HOT, WARM = 70, 40
CATEGORY_RANK = {"cold": 1, "warm": 2, "hot": 3}


def category_of(score: int) -> str:
    return "hot" if score >= HOT else "warm" if score >= WARM else "cold"


def _norm(s: Any) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(s or "").lower()).strip()


def parse_owners(lines: list[str]) -> dict[str, str]:
    """['Pune: priya@college.in', 'mumbai = desk@college.in'] -> {'pune': 'priya@college.in', ...} (city slugs)."""
    from aentazo.seo.cities import normalise_city

    out: dict[str, str] = {}
    for line in lines or []:
        m = re.match(r"\s*([^:=]+?)\s*[:=]\s*(.+?)\s*$", str(line))
        if m:
            out[normalise_city(m.group(1))] = m.group(2)
    return out


_UNIT = {"k": 1e3, "thousand": 1e3, "l": 1e5, "lac": 1e5, "lakh": 1e5, "lakhs": 1e5, "lacs": 1e5, "cr": 1e7, "crore": 1e7, "crores": 1e7,
         "m": 1e6, "mn": 1e6, "million": 1e6}


def parse_budget(value: Any) -> float | None:
    """₹1,50,000 · 1.5 lakh · 2L · 10k · 1 crore · 200000 → a number (rupees); None when no amount is stated."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return float(value) if value > 0 else None
    s = str(value).lower().replace(",", "")
    m = re.search(r"(\d+(?:\.\d+)?)\s*(k|thousand|lakhs?|lacs?|l|crores?|cr|million|mn|m)?\b", s)
    if not m:
        return None
    amount = float(m.group(1)) * _UNIT.get(m.group(2) or "", 1.0)
    return amount if amount > 0 else None


def parse_timeline_days(data: dict[str, Any]) -> int | None:
    """timeline_days (number) or a phrase: 'immediately', 'this week', 'within 2 weeks', 'next month', '3 months'."""
    v = data.get("timeline_days")
    if isinstance(v, int | float) and not isinstance(v, bool):
        return int(v)
    text = str(data.get("timeline") or v or "").lower().strip()
    if not text:
        return None
    if re.search(r"\b(immediate(ly)?|asap|urgent(ly)?|right away|today|now)\b", text):
        return 0
    if "this week" in text:
        return 7
    if "this month" in text or "next week" in text:
        return 14 if "next week" in text else 30
    if "next month" in text:
        return 45
    m = re.search(r"(\d+)\s*(day|week|month|year)s?", text)
    if m:
        n = int(m.group(1))
        return n * {"day": 1, "week": 7, "month": 30, "year": 365}[m.group(2)]
    if re.fullmatch(r"\d+", text):
        return int(text)
    return None


def _course(s: Any) -> str:
    """'B. Tech' / 'B.Tech' / 'btech' → 'btech'; 'MBA (weekend)' → 'mba weekend'."""
    t = str(s or "").lower().replace(".", " ")
    t = re.sub(r"\b([bm])\s+(tech|sc|com|ba|ca|e|arch|pharm|des|ed|phil)\b", r"\1\2", t)
    return _norm(t)


def course_matches(course: Any, active: list[str]) -> bool:
    c = _course(course)
    if not c:
        return False
    tokens = set(c.split())
    for a in active or []:
        na = _course(a)
        if na and (na == c or na in tokens or (" " in na and na in c) or c in na.split()):
            return True
    return False


@dataclass
class ScoreConfig:
    budget_threshold: float = 100_000
    service_cities: list[str] = field(default_factory=list)
    active_courses: list[str] = field(default_factory=list)
    high_intent_sources: list[str] = field(default_factory=lambda: ["apply_form", "callback", "admission_form"])
    owners: dict[str, str] = field(default_factory=dict)
    default_owner: str | None = None
    icp_industries: list[str] = field(default_factory=list)

    @classmethod
    def from_settings(cls, setting) -> ScoreConfig:
        """`setting(key, default)` = AgentCall.setting."""
        from aentazo.seo.cities import normalise_city

        return cls(
            budget_threshold=float(setting("budget_threshold", 100_000) or 0),
            service_cities=[normalise_city(c) for c in setting("service_cities", []) or [] if str(c).strip()],
            active_courses=[str(c) for c in setting("active_courses", []) or [] if str(c).strip()],
            high_intent_sources=[_norm(s).replace(" ", "_") for s in setting("high_intent_sources", ["apply_form", "callback", "admission_form"]) or []],
            owners=parse_owners(setting("owners", []) or []),
            default_owner=str(setting("default_owner", "") or "").strip() or None,
            icp_industries=[str(x) for x in setting("icp_industries", []) or [] if str(x).strip()],
        )


def _f(v: Any) -> float | None:
    try:
        return float(v) if v not in (None, "", True, False) else None
    except (TypeError, ValueError):
        return None


def _icp_match(lead: dict[str, Any], industries: list[str]) -> str | None:
    """The first wanted industry that starts a word in the lead's industry, company name or evidence."""
    if not industries:
        return None
    blob = _norm(" ".join(str(lead.get(k) or "") for k in ("industry", "company", "name", "evidence", "course")))
    for ind in industries:
        n = _norm(ind)
        if n and re.search(rf"(?<![a-z0-9]){re.escape(n)}", blob):
            return ind
    return None


def submission_id(lead: dict[str, Any]) -> str:
    """Fingerprint of one enquiry (same submitted fields → same id), used to tell a re-run from a repeat enquiry."""
    keys = ("email", "phone", "name", "city", "course", "budget", "timeline_days", "timeline", "source", "message")
    basis = json.dumps({k: lead.get(k) for k in keys}, sort_keys=True, default=str)
    return hashlib.sha1(basis.encode("utf-8")).hexdigest()[:16]


def score_lead(lead: dict[str, Any], cfg: ScoreConfig, *, duplicate_open: bool = False) -> dict[str, Any]:
    """Pure function: {score, category, score_breakdown, owner, signals}."""
    breakdown: list[str] = []
    signals: dict[str, Any] = {}
    score = 0

    budget = parse_budget(lead.get("budget"))
    signals["budget"] = budget
    if budget is not None and budget >= cfg.budget_threshold:
        score += POINTS["budget"]
        breakdown.append(f"budget ₹{budget:,.0f} ≥ ₹{cfg.budget_threshold:,.0f} (+{POINTS['budget']})")
    days = parse_timeline_days(lead)
    signals["timeline_days"] = days
    if days is not None and days <= 30:
        score += POINTS["timeline"]
        breakdown.append(f"timeline {days} day(s) ≤ 30 (+{POINTS['timeline']})")
    city = lead.get("city")
    if city and city in cfg.service_cities:
        score += POINTS["city"]
        breakdown.append(f"city {city} is in the service area (+{POINTS['city']})")
    if course_matches(lead.get("course"), cfg.active_courses):
        score += POINTS["course"]
        breakdown.append(f"course '{lead.get('course')}' matches an active programme (+{POINTS['course']})")
    if is_business_email(lead.get("email")):
        score += POINTS["business_email"]
        breakdown.append(f"business email domain (+{POINTS['business_email']})")
    source = _norm(lead.get("source")).replace(" ", "_")
    if source and source in cfg.high_intent_sources:
        score += POINTS["high_intent"]
        breakdown.append(f"high-intent source '{source}' (+{POINTS['high_intent']})")
    icp = _icp_match(lead, cfg.icp_industries)
    if icp:
        score += POINTS["icp_industry"]
        breakdown.append(f"industry matches '{icp}' (+{POINTS['icp_industry']})")
    if lead.get("email") and str(lead.get("email_status") or "") == "valid_mx":
        score += POINTS["verified_email"]
        breakdown.append(f"email domain has a mail server (+{POINTS['verified_email']})")
    if lead.get("phone"):
        score += POINTS["phone"]
        breakdown.append(f"phone published (+{POINTS['phone']})")
    if lead.get("website"):
        score += POINTS["website"]
        breakdown.append(f"own website (+{POINTS['website']})")
    intent = str(lead.get("intent") or "").lower()
    if intent in ("high", "medium"):
        score += POINTS[f"intent_{intent}"]
        breakdown.append(f"public buying-intent signal, {intent} (+{POINTS[f'intent_{intent}']})")
    rating, reviews = _f(lead.get("rating")), _f(lead.get("reviews"))
    if rating is not None and reviews is not None and rating >= 4.0 and reviews >= 20:
        score += POINTS["established"]
        breakdown.append(f"established listing: {rating:g} stars, {reviews:g} reviews (+{POINTS['established']})")
    if duplicate_open:
        score += POINTS["duplicate"]
        breakdown.append(f"duplicate of an open lead ({POINTS['duplicate']})")
    score = max(0, min(100, score))
    if not breakdown:
        breakdown.append("no scoring signal matched (+0)")
    owner = cfg.owners.get(city or "") or cfg.default_owner
    return {"score": score, "category": category_of(score), "score_breakdown": breakdown, "owner": owner, "signals": signals}


def rules_reason(result: dict[str, Any]) -> str:
    """Deterministic one-sentence reason (fallback when the model is unavailable)."""
    parts = [b.rsplit(" (", 1)[0] for b in result.get("score_breakdown") or [] if not b.startswith("no scoring signal")]
    cat = str(result.get("category") or "cold")
    if not parts:
        return f"{cat.capitalize()} lead: none of the scoring rules matched."
    return f"{cat.capitalize()} lead ({result.get('score')}/100): " + "; ".join(parts[:4]) + "."
