"""Which picture fits which image slot (pure functions; no network, no model).

The old image search sent the article keyword ("best btech colleges in pune") to Openverse as is and took the first
openly licensed result, so slots were filled with pictures of anything. Here every slot gets:

1. **terms**: the words that must show up in a fitting picture, from the slot's heading/query, the article keyword
   and the business's own subjects (city names, filler and SEO words such as "best", "top", "guide" are dropped);
2. **query variants**: the most specific phrase first, then shorter ones, so the search still finds something for a
   long heading without falling back to an unrelated picture;
3. a **relevance score** of each candidate against the terms (title, alt, tags, description, file name). A candidate
   below `min_relevance` is rejected: an empty slot is better than a wrong picture.

`library_matches` ranks the client's OWN website pictures (seo/brand.py image_library) the same way: a real photo of
the client's product, campus or shop is the exact match; stock photos come second and a branded render last.
"""

from __future__ import annotations

import re
from typing import Any

from aentazo.seo.cities import cities

STOP = {"the", "a", "an", "and", "or", "for", "to", "of", "in", "on", "with", "your", "you", "our", "we", "is", "are", "it", "how",
        "what", "why", "when", "which", "who", "best", "top", "guide", "complete", "ultimate", "list", "tips", "ways", "things",
        "near", "me", "vs", "versus", "review", "reviews", "2023", "2024", "2025", "2026", "2027", "new", "latest", "free", "online",
        "about", "from", "this", "that", "these", "those", "will", "can", "should", "do", "does", "get", "make", "all", "more", "most",
        "step", "steps", "introduction", "overview", "conclusion", "faq", "faqs", "questions", "answers", "lead", "image", "photo",
        "picture", "explained", "everything", "need", "know", "matters", "important", "benefits", "pros", "cons", "cost",
        "costs", "price", "prices", "fees", "admission", "admissions", "eligibility", "process", "apply", "full", "detailed"}
SYNONYMS = {
    "btech": ["engineering", "engineering college", "technology"], "mtech": ["engineering"], "mba": ["business school", "management"],
    "bba": ["business school"], "bca": ["computer", "programming"], "mca": ["computer", "programming"], "mbbs": ["medical college", "doctor"],
    "law": ["law school", "court"], "nursing": ["nurse", "hospital"], "pharmacy": ["pharmacy", "medicine"], "design": ["design studio"],
    "college": ["campus", "university"], "colleges": ["campus", "university"], "seo": ["search engine", "analytics"],
    "saas": ["software", "dashboard"], "ecommerce": ["online shopping"], "hotel_management": ["hotel"], "architecture": ["building"],
}
FREE_COMMERCIAL = {"pexels license", "unsplash license", "own website", "generated (brand template)"}


def _tokens(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", (text or "").lower().replace("b.tech", "btech").replace("m.tech", "mtech"))]


def _city_words() -> set[str]:
    out: set[str] = set()
    for c in cities():
        for n in c.names():
            out.update(n.split())
    return out


def content_terms(*texts: str, drop_cities: bool = True) -> list[str]:
    """Meaningful words in order of first appearance (no stop words, no city names, no numbers)."""
    city = _city_words() if drop_cities else set()
    out: list[str] = []
    for t in texts:
        for w in _tokens(t):
            if len(w) < 3 or w in STOP or w in city or w.isdigit() or w in out:
                continue
            out.append(w)
    return out


def slot_terms(slot: dict[str, Any], keyword: str, topics: list[str] | None = None) -> list[str]:
    """Words a fitting picture should show: the slot's own heading/query first, then the article keyword."""
    own = content_terms(str(slot.get("query") or "")) or content_terms(str(slot.get("after_heading") or ""))
    kw = content_terms(keyword)
    terms = own + [w for w in kw if w not in own]
    if not terms and topics:
        terms = content_terms(*topics[:2])
    return terms[:8]


def query_variants(slot: dict[str, Any], keyword: str, topics: list[str] | None = None, limit: int = 3) -> list[str]:
    """Search phrases from most to least specific; course codes are expanded to what photos are tagged with."""
    terms = slot_terms(slot, keyword, topics)
    if not terms:
        return []
    variants: list[str] = []

    def add(words: list[str]) -> None:
        q = " ".join(dict.fromkeys(words)).strip()
        if q and q not in variants:
            variants.append(q)

    add(terms[:4])
    expanded = [s for w in terms[:3] for s in SYNONYMS.get(w, [])]
    if expanded:
        add(expanded[:1] + [w for w in terms[:3] if w not in SYNONYMS][:2])
    add(terms[:2])
    if expanded:
        add(expanded[:2])
    return variants[:limit]


def candidate_text(c: dict[str, Any]) -> list[str]:
    url_name = re.sub(r"[-_]+", " ", str(c.get("url") or "").rsplit("/", 1)[-1].rsplit(".", 1)[0])
    parts = [str(c.get("alt") or ""), str(c.get("title") or ""), str(c.get("description") or ""), url_name,
             " ".join(str(t) for t in c.get("tags") or []), " ".join(str(w) for w in c.get("words") or [])]
    return _tokens(" ".join(parts))


def _stem(w: str) -> str:
    """Plural and -ing forms to one key: colleges/college, studies/study, classes/class, coding/cod."""
    if len(w) > 5 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 5 and w.endswith(("sses", "xes", "ches", "shes")):
        return w[:-2]
    if len(w) > 6 and w.endswith("ing"):
        return w[:-3]
    if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        return w[:-1]
    return w


def relevance(c: dict[str, Any], terms: list[str]) -> float:
    """0..1: share of the slot's terms (weighted: earlier terms matter more) found in what describes the picture.
    Synonyms count at half weight. A picture with no description at all scores 0."""
    if not terms:
        return 0.0
    words = {_stem(w) for w in candidate_text(c)}
    if not words:
        return 0.0
    total = got = 0.0
    for i, t in enumerate(terms):
        weight = 1.0 / (1 + 0.35 * i)
        total += weight
        if _stem(t) in words:
            got += weight
        elif any(_stem(s) in words for syn in SYNONYMS.get(t, []) for s in syn.split()):
            got += weight * 0.5
    return round(got / total, 3) if total else 0.0


def allowed_license(license: str | None, *, require_open: bool) -> bool:
    from aentazo.platform.media import is_open

    if not require_open:
        return True
    return is_open(license) or str(license or "").lower() in FREE_COMMERCIAL


def library_matches(library: list[dict[str, Any]], terms: list[str], *, min_relevance: float, used: set[str],
                    loose: bool = False) -> list[dict[str, Any]]:
    """The client's own pictures that fit the terms, best first (never one already used in this article).
    Strict: only what describes the picture itself (alt, caption, file name). `loose` also counts the words of the page
    and heading it sits on, for the second pass when nothing described the slot exactly."""
    scored = []
    for img in library or []:
        if not isinstance(img, dict) or not img.get("url") or img["url"] in used:
            continue
        view = img if loose or not img.get("own_words") else {**img, "words": img["own_words"], "heading": ""}
        score = relevance(view, terms)
        if score >= min_relevance:
            scored.append((score, img))
    scored.sort(key=lambda t: -t[0])
    out = []
    for score, img in scored:
        out.append({"url": img["url"], "thumb_url": img["url"], "page_url": img.get("page"), "source": "own_site",
                    "license": "Own website", "license_url": None, "open_license": True, "credit": None,
                    "width": img.get("width"), "height": img.get("height"), "hash": None, "alt": img.get("alt") or None,
                    "relevance": score})
    return out
