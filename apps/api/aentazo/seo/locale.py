"""City / locale keyword engine (deterministic).

    expand()        seed templates × cities × courses × modifiers → unique keywords (capped)
    cluster_key()   ONE URL PER CLUSTER: a cluster is (city, course, page type), so "best / top / fees / admission
                    btech colleges in mumbai" all map to one page instead of five competing ones
    local_check()   doorway-page guard: a page is planned only when the client's dataset has at least
                    `min_required` real local fields (fees, placement rate, NIRF rank, courses, entrance exams …)
                    for that city (and course); otherwise needs_data=True and no page is created
    plan()          clusters → page plan rows (target URL, self canonical, hub parent, priority, data status)

Cluster rule (documented for clients):
  * page_type "listing": transactional / commercial / navigational keywords with a city and a course
      cluster_id "<city>-<course>"        target "/{course}-colleges-in-{city}" (url_pattern)
  * page_type "guide": informational keywords with a city and a course
      cluster_id "<city>-<course>-guide"  target "/guides/{course}-in-{city}" (guide_pattern)
  * page_type "hub": a course but no city      cluster_id "<course>"         target "/{course}-colleges" (hub_pattern)
  * page_type "city": a city but no course     cluster_id "city-<city>"      target "/colleges-in-{city}" (city_pattern)
  * keywords with neither (competitor terms, generic seeds) are kept in the keyword map, unclustered, no page.
Canonical: every planned page canonicalises to itself; listing/guide/city pages name their course hub (or the
home page) as parent, never canonicalising to the home page."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any

from aentazo.seo.cities import display_name, normalise_city

DEFAULT_REQUIRED = ("fees_total", "placement_rate", "nirf_rank", "courses", "entrance_exams")
DEFAULT_URL_PATTERN = "/{course}-colleges-in-{city}"
DEFAULT_GUIDE_PATTERN = "/guides/{course}-in-{city}"
DEFAULT_HUB_PATTERN = "/{course}-colleges"
DEFAULT_CITY_PATTERN = "/colleges-in-{city}"
INTENT_WEIGHT = {"transactional": 1.0, "commercial": 0.9, "informational": 0.6, "navigational": 0.4}
UNCLUSTERED = "unclustered"
_PLACEHOLDER = re.compile(r"\{(city|course|modifier)\}")


def norm_keyword(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")


def course_key(text: str) -> str:
    """'B.Tech' / 'btech' / 'B Tech' → 'btech' (for matching dataset course lists)."""
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def course_label(course: str) -> str:
    c = (course or "").strip()
    return c.upper() if len(c) <= 4 else c.title()


def expand(templates: list[str], cities: list[str], courses: list[str], modifiers: list[str], cap: int) -> tuple[list[dict[str, Any]], int]:
    """(keywords, dropped_by_cap). Each keyword: {keyword, city (slug|None), course (key|None), modifier, template}.
    A placeholder a template does not use is not multiplied; a template without placeholders is used once."""
    cities = [c for c in (s.strip() for s in cities) if c]
    courses = [c for c in (s.strip() for s in courses) if c]
    modifiers = [m for m in (s.strip() for s in modifiers) if m]
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    dropped = 0
    for raw in templates:
        t = (raw or "").strip()
        if not t:
            continue
        used = set(_PLACEHOLDER.findall(t))
        city_vals: list[str | None] = list(cities) if "city" in used else [None]
        course_vals: list[str | None] = list(courses) if "course" in used else [None]
        mod_vals: list[str | None] = list(modifiers) if "modifier" in used else [None]
        if ("city" in used and not cities) or ("course" in used and not courses) or ("modifier" in used and not modifiers):
            continue
        for city in city_vals:
            for course in course_vals:
                for mod in mod_vals:
                    kw = t
                    if city is not None:
                        kw = kw.replace("{city}", city.lower())
                    if course is not None:
                        kw = kw.replace("{course}", course.lower())
                    if mod is not None:
                        kw = kw.replace("{modifier}", mod.lower())
                    kw = norm_keyword(kw)
                    if not kw or kw in seen:
                        continue
                    if len(out) >= cap:
                        dropped += 1
                        continue
                    seen.add(kw)
                    out.append({"keyword": kw, "city": normalise_city(city) if city else None,
                                "course": course_key(course) if course else None, "modifier": mod, "template": t})
    return out, dropped


def page_type_for(city: str | None, course: str | None, intent: str) -> str | None:
    if city and course:
        return "guide" if intent == "informational" else "listing"
    if course:
        return "hub"
    if city:
        return "city"
    return None


def cluster_key(city: str | None, course: str | None, intent: str) -> tuple[str, str | None]:
    """(cluster_id, page_type); page_type None = unclustered (no page is planned)."""
    ptype = page_type_for(city, course, intent)
    if ptype == "listing":
        return f"{city}-{course}", ptype
    if ptype == "guide":
        return f"{city}-{course}-guide", ptype
    if ptype == "hub":
        return f"{course}", ptype
    if ptype == "city":
        return f"city-{city}", ptype
    return UNCLUSTERED, None


@dataclass
class Patterns:
    site: str = ""
    listing: str = DEFAULT_URL_PATTERN
    guide: str = DEFAULT_GUIDE_PATTERN
    hub: str = DEFAULT_HUB_PATTERN
    city: str = DEFAULT_CITY_PATTERN

    def url(self, ptype: str | None, city: str | None, course: str | None) -> str:
        pattern = {"listing": self.listing, "guide": self.guide, "hub": self.hub, "city": self.city}.get(ptype or "", "")
        if not pattern:
            return ""
        path = pattern.replace("{city}", slug(city or "")).replace("{course}", slug(course or ""))
        path = "/" + path.lstrip("/")
        return f"{self.site.rstrip('/')}{path}" if self.site else path

    def parent(self, ptype: str | None, city: str | None, course: str | None) -> str:
        home = f"{self.site.rstrip('/')}/" if self.site else "/"
        if ptype in ("listing", "city") and course:
            return self.url("hub", None, course)
        if ptype == "guide":
            return self.url("listing", city, course)
        return home


def _present(value: Any) -> bool:
    return value not in (None, "", [], {}) and not (isinstance(value, float) and math.isnan(value))


def record_matches(rec: dict[str, Any], city: str | None, course: str | None) -> bool:
    if city:
        rc = rec.get("city")
        if not isinstance(rc, str) or normalise_city(rc) != city:
            return False
    if course:
        courses = rec.get("courses")
        if isinstance(courses, list) and courses:
            if course not in {course_key(str(c)) for c in courses}:
                return False
        elif isinstance(rec.get("course"), str) and rec["course"].strip():
            if course_key(rec["course"]) != course:
                return False
    return True


@dataclass
class LocalCheck:
    records: list[dict[str, Any]]
    present: list[str]
    missing: list[str]
    needs_data: bool
    best: dict[str, Any] = field(default_factory=dict)

    @property
    def completeness(self) -> float:
        total = len(self.present) + len(self.missing)
        return len(self.present) / total if total else 0.0


def local_check(records: list[dict[str, Any]], city: str | None, course: str | None, required: list[str], min_required: int) -> LocalCheck:
    matched = [r for r in records if record_matches(r, city, course)]
    present = [f for f in required if any(_present(r.get(f)) for r in matched)]
    missing = [f for f in required if f not in present]
    best: dict[str, Any] = {}
    if matched:
        best = max(matched, key=lambda r: (sum(1 for f in required if _present(r.get(f))), str(r.get("key") or r.get("name") or "")))
    return LocalCheck(records=matched, present=present, missing=missing, needs_data=len(present) < max(0, int(min_required)), best=best)


def priority(intents: list[str], n_keywords: int, completeness: float) -> int:
    weight = max((INTENT_WEIGHT.get(i, 0.5) for i in intents), default=0.5)
    volume = min(1.0, 0.4 + 0.15 * n_keywords)
    return int(round(100 * weight * volume * (0.5 + 0.5 * completeness)))


def pick_primary(keywords: list[dict[str, Any]]) -> dict[str, Any]:
    return sorted(keywords, key=lambda k: (-INTENT_WEIGHT.get(k.get("intent") or "", 0.5), len(k["keyword"]), k["keyword"]))[0]


def plan(keywords: list[dict[str, Any]], records: list[dict[str, Any]], *, patterns: Patterns, required: list[str],
         min_required: int) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(keyword_map rows, page_plan rows). Mutates nothing. Rows are plain dicts ready for the datasets."""
    clusters: dict[str, list[dict[str, Any]]] = {}
    rows: list[dict[str, Any]] = []
    for k in keywords:
        intent = k.get("intent") or "informational"
        cid, ptype = cluster_key(k.get("city"), k.get("course"), intent)
        row = {"keyword": k["keyword"], "city": k.get("city"), "course": k.get("course"), "intent": intent, "cluster_id": cid,
               "page_type": ptype, "source": k.get("source") or "template"}
        rows.append(row)
        if ptype is not None:
            clusters.setdefault(cid, []).append(row)
    pages: list[dict[str, Any]] = []
    for cid, members in clusters.items():
        first = members[0]
        city, course, ptype = first["city"], first["course"], first["page_type"]
        check = local_check(records, city, course, required, min_required)
        primary = pick_primary(members)
        target = patterns.url(ptype, city, course)
        prio = priority([m["intent"] for m in members], len(members), check.completeness)
        best = {k: v for k, v in check.best.items() if _present(v)} if check.best else {}
        pages.append({
            "cluster_id": cid, "primary_keyword": primary["keyword"], "city": city, "course": course, "page_type": ptype,
            "intent": primary["intent"], "target_url": target, "canonical": target, "parent_url": patterns.parent(ptype, city, course),
            "keywords": [m["keyword"] for m in members], "priority": prio, "needs_data": check.needs_data,
            "local_fields": check.present, "missing_fields": check.missing, "records": len(check.records),
            "local_data": best, "local_records": [{k: v for k, v in r.items() if _present(v)} for r in check.records[:10]],
            "city_name": display_name(city) if city else None, "course_label": course_label(course) if course else None,
        })
        for m in members:
            m["target_url"] = target
            m["priority"] = prio
            m["needs_data"] = check.needs_data
    for r in rows:
        r.setdefault("target_url", "")
        r.setdefault("priority", 0)
        r.setdefault("needs_data", False)
    pages.sort(key=lambda p: (-p["priority"], p["cluster_id"]))
    return rows, pages


def coverage(pages: list[dict[str, Any]]) -> dict[str, Any]:
    planned = [p for p in pages if not p["needs_data"]]
    held = [p for p in pages if p["needs_data"]]
    missing_by_city: dict[str, list[str]] = {}
    for p in held:
        if p.get("city"):
            missing_by_city.setdefault(p["city"], [])
            for f in p["missing_fields"]:
                if f not in missing_by_city[p["city"]]:
                    missing_by_city[p["city"]].append(f)
    return {"clusters": len(pages), "planned": len(planned), "needs_data": len(held),
            "cities": sorted({p["city"] for p in pages if p.get("city")}), "missing_by_city": missing_by_city}
