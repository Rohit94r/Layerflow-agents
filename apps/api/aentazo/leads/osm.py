"""Free business listings from OpenStreetMap (Overpass API), deterministic and key-less.

    parse_query("dental clinics in Pune")   -> ("dental clinics", "Pune")
    tags_for("dental clinics")              -> [("amenity", "dentist")]
    overpass_query("Pune", tags, limit=30)  -> Overpass QL text
    places_from(elements, city)             -> [{name, phone, website, email, address, category, maps_url, place_id}]

Only what a business itself tagged as a contact is kept (phone, website, email, contact:* variants): never a guess, never a
personal profile. Data (c) OpenStreetMap contributors, ODbL: the source link of every place is its OSM page. This is the
free default for Maps searches; a SerpApi / Google Places / Apify connection stays an optional richer provider."""

from __future__ import annotations

import re
from typing import Any

OVERPASS_URL = "https://overpass-api.de/api/interpreter"

# keyword in the search text -> OSM tags (key, value). First matching keywords win; several tags may apply.
CATEGORY_TAGS: tuple[tuple[tuple[str, ...], tuple[tuple[str, str], ...]], ...] = (
    (("dental", "dentist", "orthodont"), (("amenity", "dentist"),)),
    (("clinic", "doctor", "physician", "physio"), (("amenity", "clinic"), ("amenity", "doctors"))),
    (("hospital",), (("amenity", "hospital"),)),
    (("pharmacy", "chemist"), (("amenity", "pharmacy"),)),
    (("veterinar", "vet clinic"), (("amenity", "veterinary"),)),
    (("restaurant",), (("amenity", "restaurant"),)),
    (("cafe", "coffee"), (("amenity", "cafe"),)),
    (("bakery",), (("shop", "bakery"),)),
    (("coaching", "tuition", "training institute", "institute"), (("amenity", "training"), ("office", "educational_institution"),
                                                                    ("amenity", "language_school"))),
    (("school",), (("amenity", "school"),)),
    (("college", "university"), (("amenity", "college"), ("amenity", "university"))),
    (("gym", "fitness"), (("leisure", "fitness_centre"),)),
    (("salon", "barber", "hair"), (("shop", "hairdresser"), ("shop", "beauty"))),
    (("spa", "beauty"), (("shop", "beauty"), ("leisure", "spa"))),
    (("lawyer", "law firm", "advocate", "legal"), (("office", "lawyer"),)),
    (("accountant", "chartered accountant", "tax"), (("office", "accountant"), ("office", "tax_advisor"))),
    (("real estate", "estate agent", "property"), (("office", "estate_agent"),)),
    (("insurance",), (("office", "insurance"),)),
    (("architect",), (("office", "architect"),)),
    (("consult",), (("office", "consulting"),)),
    (("software", "it company", "it services", "web design", "app development"), (("office", "it"),)),
    (("marketing", "advertising", "digital agency", "seo agency"), (("office", "advertising_agency"), ("office", "marketing"))),
    (("logistics", "courier", "transport", "freight"), (("office", "logistics"), ("amenity", "post_office"))),
    (("travel agency", "tour operator", "travel agent"), (("shop", "travel_agency"), ("office", "travel_agent"))),
    (("hotel",), (("tourism", "hotel"),)),
    (("car repair", "garage", "mechanic", "workshop"), (("shop", "car_repair"),)),
    (("car dealer", "showroom"), (("shop", "car"),)),
    (("plumber",), (("craft", "plumber"),)),
    (("electrician",), (("craft", "electrician"),)),
    (("builder", "contractor", "construction"), (("craft", "builder"), ("office", "construction_company"))),
    (("furniture",), (("shop", "furniture"),)),
    (("jewel",), (("shop", "jewelry"),)),
    (("supermarket", "grocery"), (("shop", "supermarket"), ("shop", "convenience"))),
    (("clothing", "boutique", "fashion"), (("shop", "clothes"), ("shop", "boutique"))),
    (("photograph",), (("craft", "photographer"), ("shop", "photo"))),
    (("printing", "print shop"), (("craft", "printer"), ("shop", "copyshop"))),
)
GENERIC_WORDS = {"best", "top", "good", "near", "me", "companies", "company", "services", "service", "firms", "firm", "shops", "shop",
                 "stores", "store", "centres", "centers", "center", "centre", "in", "the", "and", "of"}


def parse_query(query: str, default_region: str = "") -> tuple[str, str]:
    """'dental clinics in Pune' -> ('dental clinics', 'Pune'); no ' in ' -> (query, default_region)."""
    q = " ".join(str(query or "").split())
    m = re.match(r"^(.*)\s+in\s+([^,]+?)(?:,.*)?$", q, re.I)
    if m and m.group(1).strip():
        return m.group(1).strip(), m.group(2).strip()
    return q, (default_region or "").strip()


def tags_for(category: str) -> list[tuple[str, str]]:
    text = str(category or "").lower()
    out: list[tuple[str, str]] = []
    for words, tags in CATEGORY_TAGS:
        if any(w in text for w in words):
            out += [t for t in tags if t not in out]
    return out


def _ql_str(v: str) -> str:
    return '"' + re.sub(r'[\\"\n\r]', " ", str(v)).strip() + '"'


def overpass_query(region: str, tags: list[tuple[str, str]], category: str, limit: int, timeout: int = 40) -> str:
    """Overpass QL: businesses with a name inside the named administrative area. Without a known tag the category words
    are matched against the business name (case-insensitive)."""
    limit = max(1, min(int(limit or 30), 200))
    area = f"area[name={_ql_str(region)}][boundary=administrative]->.a;"
    if tags:
        body = "".join(f"nwr(area.a)[{_ql_str(k)}={_ql_str(v)}][name];" for k, v in tags)
    else:
        words = [w for w in re.findall(r"[a-z0-9]+", str(category).lower()) if w not in GENERIC_WORDS and len(w) > 2][:3]
        if not words:
            return ""
        body = f"nwr(area.a)[name~{_ql_str('|'.join(words))},i];"
    return f"[out:json][timeout:{timeout}];{area}({body});out center tags {limit};"


def _tag(tags: dict[str, Any], *keys: str) -> str | None:
    for k in keys:
        v = str(tags.get(k) or "").strip()
        if v:
            return v.split(";")[0].strip() or None
    return None


def _address(tags: dict[str, Any]) -> str | None:
    full = _tag(tags, "addr:full")
    if full:
        return full
    parts = [_tag(tags, k) for k in ("addr:housenumber", "addr:street", "addr:suburb", "addr:city", "addr:postcode")]
    s = ", ".join(p for p in parts if p)
    return s or None


def places_from(elements: list[dict[str, Any]], limit: int = 30) -> list[dict[str, Any]]:
    """Normalise Overpass elements. A place needs a name and at least one published contact (phone, email or website)."""
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for el in elements or []:
        tags = el.get("tags") if isinstance(el, dict) else None
        if not isinstance(tags, dict):
            continue
        name = _tag(tags, "name")
        phone = _tag(tags, "phone", "contact:phone", "contact:mobile", "mobile")
        website = _tag(tags, "website", "contact:website", "url")
        email = _tag(tags, "email", "contact:email")
        if not name or not (phone or website or email):
            continue
        pid = f"osm:{el.get('type', 'node')}/{el.get('id')}"
        if pid in seen:
            continue
        seen.add(pid)
        category = next((str(tags[k]) for k in ("amenity", "shop", "office", "craft", "leisure", "tourism") if tags.get(k)), None)
        out.append({"name": name, "address": _address(tags), "phone": phone, "website": website, "email": email,
                    "maps_url": f"https://www.openstreetmap.org/{el.get('type', 'node')}/{el.get('id')}",
                    "rating": None, "reviews": None, "category": (category or "").replace("_", " ") or None, "place_id": pid})
        if len(out) >= limit:
            break
    return out
