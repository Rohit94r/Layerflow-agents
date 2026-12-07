"""SEO metadata built by rules, not by a model: title tag 30–60 characters (different from the H1), meta description
140–158 characters with one concrete detail, a 3–8 word slug that matches the planned URL, a self-referencing
canonical, Open Graph tags and the keyword list. Candidates are tried in a fixed order and the first one that
passes every validator wins, so the same article always gets the same metadata."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit

from aentazo.seo.checklist import h1_of, headline_case, plain
from aentazo.services.seo_rules import META_MAX, META_MIN, extract_keywords, fit_meta, fit_title, validate_meta, validate_title_tag
from aentazo.services.slug import slugify, validate_slug
from aentazo.services.text import normalize_space, sentences, truncate_words

TITLE_SUFFIXES = ("Key Facts and Figures", "What to Check Before You Apply", "A Practical Guide", "Facts, Costs and Outcomes",
                  "What the Data Shows")


def _clean_title(t: str) -> str:
    return fit_title(normalize_space(re.sub(r"[#*_`]+", "", t or "")))


def title_candidates(h1: str, keyword: str, sections: list[str], hint: str | None) -> list[str]:
    kw = headline_case(keyword) if keyword else ""
    raw = [hint or ""]
    if kw:
        raw += [f"{kw}: {s}" for s in sections[:2]]
        raw += [f"{kw}: {s}" for s in TITLE_SUFFIXES]
        raw.append(kw)
    raw += [h1, f"{h1}: {TITLE_SUFFIXES[0]}"]
    out = []
    for r in raw:
        t = _clean_title(r)
        if t and t not in out:
            out.append(t)
    return out


def choose_title(h1: str, keyword: str, sections: list[str], hint: str | None, brand: str) -> tuple[str, list[str]]:
    candidates = title_candidates(h1, keyword, sections, hint)
    for t in candidates:
        if not validate_title_tag(t, h1=h1, brand=brand or ""):
            return t, []
    best = candidates[0] if candidates else _clean_title(h1)
    return best, validate_title_tag(best, h1=h1, brand=brand or "")


def choose_meta(summary: str, body_md: str, keyword: str) -> tuple[str, list[str]]:
    """Grow a description sentence by sentence from the summary and body until it is in range; prefer the first
    window that also carries a concrete detail (a number or a name), as the validator asks."""
    pool = [s for s in sentences(plain(summary)) + sentences(plain(body_md)) if 30 <= len(s) <= 400]
    seen: list[str] = []
    for s in pool:
        if s not in seen:
            seen.append(s)
    candidates: list[str] = []
    for start in range(min(len(seen), 8)):
        text = ""
        for s in seen[start:]:
            text = f"{text} {s}".strip()
            if len(text) >= META_MIN:
                break
        if text:
            candidates.append(fit_meta(text))
    for c in candidates:
        if not validate_meta(c):
            return c, []
    best = next((c for c in candidates if META_MIN <= len(c) <= META_MAX), candidates[0] if candidates else "")
    if len(best) < META_MIN and keyword:
        best = fit_meta(f"{best} A guide to {keyword} with sourced figures.".strip())
    return best, validate_meta(best)


def slug_for(target_url: str | None, keyword: str, h1: str) -> tuple[str, list[str]]:
    """The planned URL's last segment when it is a valid slug (the page plan decided the URL); else the keyword,
    else the H1."""
    options = []
    if target_url:
        seg = urlsplit(target_url).path.rstrip("/").rsplit("/", 1)[-1]
        if seg:
            options.append(seg.lower())
    options += [slugify(keyword) if keyword else "", slugify(h1)]
    for s in options:
        if s and not validate_slug(s):
            return s, []
    s = next((o for o in options if o), "article")
    return s, validate_slug(s)


def build_seo(item: Any, *, site_url: str, path_prefix: str, brand: str, preferred_keywords: list[str] | None = None) -> dict[str, Any]:
    data = item.data or {}
    existing = data.get("seo") if isinstance(data.get("seo"), dict) else {}
    md = item.formats.get("article") or item.formats.get("blog_post") or item.main_body()
    h1 = h1_of(md) or item.title
    body_text = plain(md)
    keyword = str(data.get("keyword") or "").strip().lower()
    blob = f"{h1} {body_text}".lower()
    keywords = [k.lower() for k in preferred_keywords or [] if k and k.lower() in blob]
    if keyword and keyword not in keywords:
        keywords.insert(0, keyword)
    for k in extract_keywords(h1, body_text, top=12):
        if len(keywords) >= 8:
            break
        if k not in keywords and not any(k in p or p in k for p in keywords):
            keywords.append(k)
    sections = [re.sub(r"^#+\s*", "", ln).strip() for ln in md.splitlines() if ln.startswith("## ")]
    outline = data.get("outline") if isinstance(data.get("outline"), dict) else {}
    title, title_issues = choose_title(h1, keyword, sections, outline.get("title_tag"), brand)
    meta, meta_issues = choose_meta(item.summary or "", md, keyword)
    target = data.get("canonical") or data.get("target_url")
    slug, slug_issues = slug_for(target, keyword, h1)
    site = (site_url or "").rstrip("/")
    prefix = "/" + path_prefix.strip("/") if (path_prefix or "").strip("/") else ""
    canonical = str(target or (f"{site}{prefix}/{slug}" if site else ""))
    image = item.image_url or next((i.get("url") for i in data.get("images") or [] if isinstance(i, dict) and i.get("url")), None)
    issues = title_issues + meta_issues + slug_issues
    if not canonical.startswith(("http://", "https://")):
        issues.append("No canonical URL: set the website address (site_url) or plan the page first")
    og = {"title": title, "description": meta, "url": canonical or None, "type": "article", "image": image, "site_name": brand or None}
    seo = {
        **existing,
        "title_tag": title,
        "meta_description": meta,
        "slug": slug,
        "canonical_url": canonical or None,
        "og": og,
        "og_title": title,
        "og_description": meta,
        "primary_keyword": keyword or (keywords[0] if keywords else None),
        "keywords": keywords,
        "json_ld": existing.get("json_ld") or [],
        "issues": issues,
        "h1": h1,
    }
    return seo


def validate_seo(seo: dict[str, Any], *, brand: str = "") -> list[str]:
    """Every rule the SEO block must pass (used by the SEO Applier's final check)."""
    issues: list[str] = []
    issues += validate_title_tag(str(seo.get("title_tag") or ""), h1=seo.get("h1"), brand=brand or "")
    issues += validate_meta(str(seo.get("meta_description") or ""))
    issues += validate_slug(str(seo.get("slug") or ""))
    canonical = str(seo.get("canonical_url") or "")
    if not canonical.startswith(("http://", "https://")):
        issues.append("Canonical URL missing")
    og = seo.get("og") if isinstance(seo.get("og"), dict) else {}
    for k in ("title", "description", "url"):
        if not og.get(k):
            issues.append(f"Open Graph {k} missing")
    return list(dict.fromkeys(issues))


def summary_from(md: str, limit: int = 280) -> str:
    text = plain(re.sub(r"^#\s+.+?$", "", md or "", count=1, flags=re.M))
    first = " ".join(sentences(text)[:2])
    return truncate_words(first or text, limit)
