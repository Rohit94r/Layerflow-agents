"""Internal link graph and anchor planning (deterministic).

    build_graph()     page URL → set of same-site URLs it links to (canonicalised)
    orphans()         fetched pages nobody links to (the home page is never an orphan)
    hub_spoke_gaps()  for planned pages: the hub must link down to each city page and each city page back to its hub
    anchor_plan()     links a new page should carry: its hub, sibling city pages of the same course, related content,
                      always with descriptive anchors (never "click here")."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit

from aentazo.seo.cities import display_name
from aentazo.seo.locale import course_label
from aentazo.platform.extract import parse_html
from aentazo.platform.webparse import page_links
from aentazo.services.canonical import canonicalize
from aentazo.services.text import content_tokens

BANNED_ANCHORS = frozenset({"click here", "read more", "here", "this", "link", "learn more", "more", "this page", "go", "view"})


def canon(url: str) -> str:
    try:
        return canonicalize(url)
    except Exception:  # a malformed URL never breaks the graph
        return url


def build_graph(html_by_url: dict[str, str]) -> dict[str, set[str]]:
    graph: dict[str, set[str]] = {}
    for url, html in html_by_url.items():
        if not html:
            continue
        src = canon(url)
        graph.setdefault(src, set())
        for link, _anchor in page_links(parse_html(html), url, same_site=True):
            dst = canon(link)
            if dst != src:
                graph[src].add(dst)
    return graph


def inbound(graph: dict[str, set[str]]) -> dict[str, int]:
    counts = {u: 0 for u in graph}
    for src, dsts in graph.items():
        for d in dsts:
            if d != src:
                counts[d] = counts.get(d, 0) + 1
    return counts


def is_home(url: str) -> bool:
    return urlsplit(url).path in ("", "/")


def orphans(graph: dict[str, set[str]]) -> list[str]:
    counts = inbound(graph)
    return sorted(u for u in graph if counts.get(u, 0) == 0 and not is_home(u))


def hub_spoke_gaps(plan_rows: list[dict[str, Any]], graph: dict[str, set[str]]) -> list[dict[str, str]]:
    """Only pages that exist in the crawl are judged (a planned page not live yet is not a gap)."""
    gaps = []
    for row in plan_rows:
        if row.get("needs_data") or not row.get("target_url") or not row.get("parent_url"):
            continue
        child, parent = canon(row["target_url"]), canon(row["parent_url"])
        if child not in graph or parent not in graph or is_home(parent):
            continue
        if child not in graph[parent]:
            gaps.append({"url": parent, "issue": "hub_missing_link", "evidence": f"{parent} does not link to {child}"})
        if parent not in graph[child]:
            gaps.append({"url": child, "issue": "missing_hub_link", "evidence": f"{child} does not link back to its hub {parent}"})
    return gaps


def good_anchor(anchor: str) -> bool:
    a = re.sub(r"\s+", " ", (anchor or "").strip().lower())
    return bool(a) and a not in BANNED_ANCHORS and len(a.split()) >= 2


def _overlap(a: str, b: str) -> float:
    ta, tb = set(content_tokens(a)), set(content_tokens(b))
    return len(ta & tb) / len(ta) if ta else 0.0


def anchor_plan(item_data: dict[str, Any], title: str, plan_rows: list[dict[str, Any]], content: list[dict[str, Any]], *,
                limit: int = 5) -> list[dict[str, str]]:
    """[{href, anchor, reason}] for one new page."""
    own = {canon(u) for u in (item_data.get("target_url"), item_data.get("canonical")) if u}
    course, city = item_data.get("course"), item_data.get("city")
    out: list[dict[str, str]] = []
    seen: set[str] = set(own)

    def add(href: str | None, anchor: str, reason: str) -> None:
        if not href or len(out) >= limit:
            return
        c = canon(href)
        if c in seen or not good_anchor(anchor):
            return
        seen.add(c)
        out.append({"href": href, "anchor": anchor.strip(), "reason": reason})

    parent = item_data.get("parent_url")
    if parent and course and not is_home(parent):
        add(parent, f"{course_label(course)} colleges across India", "hub page of this course")
    elif parent and not is_home(parent):
        add(parent, f"All {title.split(':')[0].strip()[:60]} options", "parent page")
    for row in plan_rows:
        if row.get("needs_data") or not row.get("target_url"):
            continue
        if course and row.get("course") == course and row.get("city") and row.get("city") != city and row.get("page_type") == "listing":
            add(row["target_url"], f"{course_label(course)} colleges in {display_name(row['city'])}", "same course, another city")
    if city and course:
        for row in plan_rows:
            if row.get("city") == city and row.get("course") == course and row.get("page_type") == "guide" and not row.get("needs_data"):
                add(row["target_url"], f"{course_label(course)} admission guide for {display_name(city)}", "guide for the same city")
    topic = " ".join(str(x) for x in (item_data.get("keyword"), title) if x)
    scored = sorted(((_overlap(topic, f"{c.get('title')} {c.get('summary') or ''}"), c) for c in content
                     if c.get("status") == "published" and (c.get("seo") or {}).get("canonical_url")), key=lambda t: -t[0])
    for score, c in scored:
        if score < 0.25:
            break
        add(c["seo"]["canonical_url"], str(c.get("title") or "")[:90], f"related published article ({int(score * 100)}% topic overlap)")
    return out


def orphan_confidence(url: str, *, crawled: int, listed: int | None) -> str:
    """How sure we are that a page with no inbound link really is an orphan.

    'verified orphan' only when the crawl covered every page the sitemap lists; otherwise the link may sit on a page that
    was not crawled ('not found in sample')."""
    if listed is not None and listed > 0 and crawled >= listed:
        return "verified orphan: every sitemap page was crawled and none links here"
    return f"not found in sample: {crawled} of {listed if listed else 'an unknown number of'} page(s) crawled, so a link may exist on a page not read"


def action_plan(sources: dict[str, set[str]], *, targets: list[dict[str, Any]], inbound_counts: dict[str, int], crawled: int, listed: int | None,
                 limit_per_target: int = 3) -> list[dict[str, str]]:
    """Link actions for pages that need more internal links.

    targets: [{url, title, keywords?}] pages to strengthen (orphans first). For each, source pages that share its topic and do
    not already link to it. Every row: source_url, target_url, anchor, placement, reason, risk, orphan_confidence."""
    rows: list[dict[str, str]] = []
    titles = {canon(t["url"]): t for t in targets}
    for tgt in targets:
        target = canon(tgt["url"])
        topic = " ".join(str(x) for x in (tgt.get("title"), tgt.get("keywords")) if x)
        anchor = str(tgt.get("anchor") or tgt.get("title") or "").split("|")[0].split(" - ")[0].strip()[:70]
        if not good_anchor(anchor):
            continue
        cands = []
        for src, dsts in sources.items():
            if src == target or target in dsts:
                continue
            src_title = (titles.get(src) or {}).get("title") or urlsplit(src).path.replace("-", " ").replace("/", " ")
            score = _overlap(topic, str(src_title))
            if score > 0 or is_home(src):
                cands.append((score + (0.05 if inbound_counts.get(src, 0) > 2 else 0), src))
        cands.sort(key=lambda t: (-t[0], t[1]))
        conf = orphan_confidence(target, crawled=crawled, listed=listed) if inbound_counts.get(target, 0) == 0 else ""
        for score, src in cands[:limit_per_target]:
            rows.append({"source_url": src, "target_url": tgt["url"], "anchor": anchor,
                         "placement": "inside the body text where the topic is first mentioned (not the footer or a link dump)" if not is_home(src) else "in the main navigation or a featured-pages block",
                         "reason": ("orphan: no internal link points to it" if conf else f"related topic ({int(score * 100)}% overlap), currently {inbound_counts.get(target, 0)} inbound link(s)"),
                         "risk": "low" if score >= 0.4 else "medium: topics only partly overlap, keep the sentence natural and relevant",
                         "orphan_confidence": conf, "verify": f"Re-crawl: {src} now contains a link to {tgt['url']} and {tgt['url']} has at least one inbound link"})
    return rows
