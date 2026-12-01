"""JSON-LD (schema.org) builders and a strict validator for the types the SEO team publishes:
Article, CollectionPage, ItemList, FAQPage, BreadcrumbList, WebPage.

The validator checks required properties, allowed top-level properties per type (no invented fields), absolute
http(s) URLs, ISO-8601 dates and list positions. An invalid block is removed before publishing, never "fixed" by
guessing values."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

CONTEXT = "https://schema.org"
REQUIRED: dict[str, tuple[str, ...]] = {
    "Article": ("@context", "headline", "author", "publisher", "datePublished", "mainEntityOfPage"),
    "CollectionPage": ("@context", "name", "url"),
    "ItemList": ("itemListElement",),
    "FAQPage": ("@context", "mainEntity"),
    "BreadcrumbList": ("@context", "itemListElement"),
    "WebPage": ("@context", "name", "url"),
}
ALLOWED: dict[str, frozenset[str]] = {
    "Article": frozenset({"@context", "@type", "@id", "headline", "description", "image", "author", "publisher", "datePublished",
                          "dateModified", "mainEntityOfPage", "url", "keywords", "articleSection", "inLanguage", "about", "wordCount"}),
    "CollectionPage": frozenset({"@context", "@type", "@id", "name", "url", "description", "mainEntity", "about", "inLanguage",
                                 "breadcrumb", "isPartOf", "dateModified"}),
    "ItemList": frozenset({"@context", "@type", "@id", "name", "itemListElement", "numberOfItems", "itemListOrder"}),
    "FAQPage": frozenset({"@context", "@type", "@id", "mainEntity", "url", "name", "inLanguage"}),
    "BreadcrumbList": frozenset({"@context", "@type", "@id", "itemListElement"}),
    "WebPage": frozenset({"@context", "@type", "@id", "name", "url", "description", "breadcrumb", "isPartOf", "inLanguage", "dateModified"}),
}
URL_KEYS = ("url", "@id", "item")
DATE_KEYS = ("datePublished", "dateModified")


def _clean(d: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in d.items() if v not in (None, "", [], {})}


def is_url(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    parts = urlsplit(value)
    return parts.scheme in ("http", "https") and bool(parts.netloc)


def org(name: str, logo_url: str | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {"@type": "Organization", "name": name}
    if logo_url and is_url(logo_url):
        out["logo"] = {"@type": "ImageObject", "url": logo_url}
    return out


def article(*, headline: str, description: str | None, url: str | None, brand: str, logo_url: str | None, published: str,
            modified: str | None = None, images: list[str] | None = None, keywords: list[str] | None = None) -> dict[str, Any]:
    block: dict[str, Any] = {
        "@context": CONTEXT, "@type": "Article", "headline": headline[:110], "description": description,
        "author": org(brand), "publisher": org(brand, logo_url), "datePublished": published, "dateModified": modified or published,
        "keywords": ", ".join(keywords or []) or None,
    }
    if url:
        block["mainEntityOfPage"] = {"@type": "WebPage", "@id": url}
        block["url"] = url
    imgs = [u for u in images or [] if is_url(u)]
    if imgs:
        block["image"] = imgs
    return _clean(block)


def item_list(entries: list[tuple[str, str | None]], name: str | None = None) -> dict[str, Any]:
    elements = []
    for i, (label, link) in enumerate(entries, 1):
        el: dict[str, Any] = {"@type": "ListItem", "position": i, "name": label}
        if link and is_url(link):
            el["url"] = link
        elements.append(el)
    return _clean({"@type": "ItemList", "name": name, "numberOfItems": len(elements), "itemListElement": elements})


def collection_page(*, name: str, url: str, description: str | None, entries: list[tuple[str, str | None]]) -> dict[str, Any]:
    block = {"@context": CONTEXT, "@type": "CollectionPage", "name": name, "url": url, "description": description}
    if entries:
        block["mainEntity"] = item_list(entries, name)
    return _clean(block)


def faq_page(faqs: list[dict[str, Any]], url: str | None = None) -> dict[str, Any] | None:
    qs = []
    for f in faqs:
        q = str(f.get("q") or f.get("question") or "").strip()
        a = str(f.get("a") or f.get("answer") or "").strip()
        if q and a:
            qs.append({"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}})
    if not qs:
        return None
    return _clean({"@context": CONTEXT, "@type": "FAQPage", "mainEntity": qs, "url": url if url and is_url(url) else None})


def breadcrumb_list(crumbs: list[tuple[str, str]]) -> dict[str, Any] | None:
    elements = [{"@type": "ListItem", "position": i, "name": name, "item": link}
                for i, (name, link) in enumerate([(n, u) for n, u in crumbs if n and is_url(u)], 1)]
    if not elements:
        return None
    return {"@context": CONTEXT, "@type": "BreadcrumbList", "itemListElement": elements}


def web_page(*, name: str, url: str, description: str | None = None) -> dict[str, Any]:
    return _clean({"@context": CONTEXT, "@type": "WebPage", "name": name, "url": url, "description": description})


def crumbs_from_url(url: str, home_name: str = "Home") -> list[tuple[str, str]]:
    """Home → each path segment (title-cased from the slug) for a page URL."""
    parts = urlsplit(url or "")
    if parts.scheme not in ("http", "https"):
        return []
    base = f"{parts.scheme}://{parts.netloc}"
    crumbs = [(home_name, f"{base}/")]
    path = ""
    for seg in [s for s in parts.path.split("/") if s]:
        path += f"/{seg}"
        crumbs.append((seg.replace("-", " ").replace("_", " ").strip().capitalize(), f"{base}{path}"))
    return crumbs


def _type_of(block: dict[str, Any]) -> str:
    t = block.get("@type")
    return t[0] if isinstance(t, list) and t else str(t or "")


def _iso(value: Any) -> bool:
    if not isinstance(value, str) or not value:
        return False
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
        return True
    except ValueError:
        return False


def _check_list_items(elements: Any, where: str, *, need_link: str | None = None) -> list[str]:
    if not isinstance(elements, list) or not elements:
        return [f"{where}: itemListElement must be a non-empty list"]
    issues = []
    for i, el in enumerate(elements, 1):
        if not isinstance(el, dict) or el.get("@type") != "ListItem":
            issues.append(f"{where}: element {i} must be a ListItem")
            continue
        if el.get("position") != i:
            issues.append(f"{where}: element {i} has position {el.get('position')} (expected {i})")
        if not el.get("name") and not isinstance(el.get("item"), dict):
            issues.append(f"{where}: element {i} has no name")
        if need_link and not is_url(el.get(need_link)):
            issues.append(f"{where}: element {i} needs an absolute {need_link} URL")
    return issues


def validate_block(block: Any) -> list[str]:
    """Problems of one JSON-LD block (empty list = valid)."""
    if not isinstance(block, dict):
        return ["block is not an object"]
    t = _type_of(block)
    if t not in REQUIRED:
        return [f"unsupported @type '{t or '?'}'"]
    where = t
    issues = [f"{where}: missing '{k}'" for k in REQUIRED[t] if block.get(k) in (None, "", [], {})]
    if "@context" in block and block.get("@context") not in (CONTEXT, "http://schema.org", "https://schema.org/"):
        issues.append(f"{where}: @context must be {CONTEXT}")
    unknown = sorted(set(block) - ALLOWED[t])
    if unknown:
        issues.append(f"{where}: unknown field(s) {', '.join(unknown)}")
    for k in URL_KEYS:
        if k in block and isinstance(block[k], str) and not is_url(block[k]):
            issues.append(f"{where}: '{k}' must be an absolute http(s) URL")
    for k in DATE_KEYS:
        if k in block and not _iso(block[k]):
            issues.append(f"{where}: '{k}' must be an ISO-8601 date")
    if t == "Article":
        if len(str(block.get("headline") or "")) > 110:
            issues.append("Article: headline exceeds 110 characters")
        for k in ("author", "publisher"):
            if isinstance(block.get(k), dict) and not block[k].get("name"):
                issues.append(f"Article: {k} needs a name")
        mep = block.get("mainEntityOfPage")
        if isinstance(mep, dict) and not is_url(mep.get("@id")):
            issues.append("Article: mainEntityOfPage @id must be an absolute URL")
        imgs = block.get("image")
        if imgs is not None and not all(is_url(u) for u in (imgs if isinstance(imgs, list) else [imgs])):
            issues.append("Article: every image must be an absolute URL")
    elif t == "CollectionPage" and isinstance(block.get("mainEntity"), dict):
        issues += validate_block({**block["mainEntity"]})
    elif t == "ItemList":
        issues += _check_list_items(block.get("itemListElement"), "ItemList")
    elif t == "BreadcrumbList":
        issues += _check_list_items(block.get("itemListElement"), "BreadcrumbList", need_link="item")
    elif t == "FAQPage":
        qs = block.get("mainEntity")
        if not isinstance(qs, list) or not qs:
            issues.append("FAQPage: mainEntity must list the questions")
        else:
            for i, q in enumerate(qs, 1):
                if not isinstance(q, dict) or q.get("@type") != "Question" or not q.get("name"):
                    issues.append(f"FAQPage: question {i} needs @type Question and a name")
                elif not isinstance(q.get("acceptedAnswer"), dict) or not q["acceptedAnswer"].get("text"):
                    issues.append(f"FAQPage: question {i} needs acceptedAnswer.text")
    return issues


def validate(blocks: Any) -> list[dict[str, Any]]:
    """[{index, type, issues}] for every block (valid blocks have issues=[])."""
    items = blocks if isinstance(blocks, list) else [blocks] if blocks else []
    return [{"index": i, "type": _type_of(b) if isinstance(b, dict) else "?", "issues": validate_block(b)} for i, b in enumerate(items)]


def merge(existing: Any, new_blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Replace blocks of the same @type, keep the others (so re-running never duplicates a block)."""
    new_types = {_type_of(b) for b in new_blocks}
    kept = [b for b in (existing if isinstance(existing, list) else [existing] if isinstance(existing, dict) else [])
            if isinstance(b, dict) and _type_of(b) not in new_types]
    return [*kept, *new_blocks]
