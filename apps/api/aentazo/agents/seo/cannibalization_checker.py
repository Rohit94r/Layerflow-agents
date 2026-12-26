"""Keyword Cannibalization Checker (@self): rules only, no model.

Pages compared: the workspace's content (published, approved and — with `include_drafts` — drafts), the keyword map's target
pages (`keyword_map_dataset`) and the pages of the site audit (`audit_dataset`). Each page gets its target keyword: the SEO
primary keyword, else its first SEO keyword, else its title tag, else its title (keyword map rows: their keyword). Keywords
become sets of normalised words (lower case, accents folded, stop words and trailing plural "s" removed).

Two pages conflict when their keyword word sets overlap at least `similarity` (Jaccard), they are different pages (different
URL / record) and at least one of them is an article. Conflicts are grouped (union-find); each group becomes one item with:
  * action merge      every page is live and the keywords are near-identical (≥ 0.85): merge into the strongest, 301 the rest;
  * action canonical  every page is live and the overlap is partial: keep both, canonical the weaker to the stronger or
                      rewrite it for a different keyword;
  * action retarget   a page is not live yet (draft / planned): give it a different keyword before it goes out.
The page kept is the live one with the best quality score, then the oldest. Every item cites the records it compares."""

from __future__ import annotations

import re
from typing import Any

from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem
from aentazo.services.text import STOPWORDS, ascii_fold

MERGE_AT = 0.85
LIVE = ("published", "live")  # a published article, or a page of the site audit


def tokens(text: str) -> frozenset[str]:
    out = set()
    for w in re.findall(r"[a-z0-9]+", ascii_fold(str(text or "")).lower()):
        if w in STOPWORDS or len(w) < 2:
            continue
        out.add(w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w)
    return frozenset(out)


def jaccard(a: frozenset[str], b: frozenset[str]) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def _live_url(rec: dict[str, Any]) -> str | None:
    return next((p.get("url") for p in rec.get("publications") or [] if isinstance(p, dict) and p.get("status") == "published" and p.get("url")),
                None)


def content_page(rec: dict[str, Any]) -> dict[str, Any]:
    seo = rec.get("seo") if isinstance(rec.get("seo"), dict) else {}
    kws = [str(k) for k in seo.get("keywords") or [] if str(k).strip()]
    field, keyword = next(((f, v) for f, v in (("seo.primary_keyword", seo.get("primary_keyword")), ("seo.keywords", kws[0] if kws else None),
                                              ("seo.title_tag", seo.get("title_tag")), ("title", rec.get("title"))) if v and str(v).strip()),
                          ("title", rec.get("title") or rec.get("slug") or ""))
    q = rec.get("quality") if isinstance(rec.get("quality"), dict) else {}
    score = q.get("score") if isinstance(q.get("score"), int | float) and not isinstance(q.get("score"), bool) else None
    return {"record": f"content:{rec['id']}", "title": str(rec.get("title") or ""), "url": _live_url(rec) or None, "status": rec.get("status"),
            "keyword": str(keyword), "field": field, "article": True, "score": score,
            "since": str(rec.get("published_at") or rec.get("created_at") or ""), "slug": str(rec.get("slug") or "")}


def _url_key(url: str | None) -> str:
    return re.sub(r"^https?://(www\.)?", "", str(url or "")).rstrip("/").lower()


def clusters(pages: list[dict[str, Any]], threshold: float) -> list[tuple[list[int], float]]:
    """Groups of conflicting page indexes with the lowest pairwise overlap that linked them."""
    toks = [tokens(p["keyword"]) for p in pages]
    parent = list(range(len(pages)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    link: dict[tuple[int, int], float] = {}
    for i in range(len(pages)):
        for j in range(i + 1, len(pages)):
            a, b = pages[i], pages[j]
            if not (a["article"] or b["article"]):
                continue  # two site pages / planned pages are the keyword map's business, not a content conflict
            if a["url"] and b["url"] and _url_key(a["url"]) == _url_key(b["url"]):
                continue  # the same page seen twice (the article and its live URL)
            if a["article"] and b["article"] is False and a["slug"] and _url_key(b["url"]).endswith("/" + a["slug"]):
                continue
            if b["article"] and a["article"] is False and b["slug"] and _url_key(a["url"]).endswith("/" + b["slug"]):
                continue
            sim = jaccard(toks[i], toks[j])
            if sim >= threshold:
                link[(i, j)] = sim
                parent[find(i)] = find(j)
    groups: dict[int, list[int]] = {}
    for i in range(len(pages)):
        groups.setdefault(find(i), []).append(i)
    out = []
    for members in groups.values():
        if len(members) < 2:
            continue
        sims = [s for (i, j), s in link.items() if i in members and j in members]
        out.append((sorted(members), round(min(sims), 2) if sims else threshold))
    return out


def _strength(p: dict[str, Any]) -> tuple:
    live = p["status"] in LIVE
    return (0 if live else 1, -(p["score"] if p["score"] is not None else -1), p["since"] or "9999")


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    threshold = max(0.5, min(0.95, float(call.setting("similarity", 0.6))))
    statuses = {"published", "approved"} | ({"draft"} if call.setting("include_drafts", True) else set())
    content = await call.tool("content.list", summary=lambda r: {"items": len(r)}, limit=1000)
    pages = [content_page(c) for c in content if c.get("status") in statuses]

    async def rows(key: str) -> list[dict[str, Any]]:
        ds = call.setting(key, "")
        return await call.tool("dataset.query", summary=lambda r: {"records": len(r)}, dataset_id=ds, limit=5000) if ds else []

    for r in await rows("keyword_map_dataset"):
        if r.get("keyword") and r.get("target_url"):
            pages.append({"record": f"seo-keyword-map:{r['keyword']}", "title": str(r.get("target_url")), "url": str(r["target_url"]),
                          "status": "planned", "keyword": str(r["keyword"]), "field": "keyword", "article": False, "score": None,
                          "since": "", "slug": ""})
    for r in await rows("audit_dataset"):
        if r.get("url") and r.get("title") and (r.get("status") in (None, 200) or r.get("indexable") is True):
            pages.append({"record": f"seo-audit:{r['url']}", "title": str(r["title"]), "url": str(r["url"]), "status": "live",
                          "keyword": str(r["title"]), "field": "title", "article": False, "score": None, "since": "", "slug": ""})

    out: list[FlowItem] = []
    for members, sim in clusters(pages, threshold):
        group = sorted((pages[i] for i in members), key=_strength)
        keep = group[0]
        live = all(p["status"] in LIVE for p in group)
        action = "merge" if live and sim >= MERGE_AT else "canonical" if live else "retarget"
        others = ", ".join(f"'{p['title'][:60]}'" for p in group[1:])
        keep_name = f"'{keep['title'][:60]}'"
        if action == "merge":
            rec_text = f"Merge {others} into {keep_name} and 301-redirect the old URL(s) to it."
        elif action == "canonical":
            rec_text = f"Keep {keep_name}. Point a canonical from {others} to it, or rewrite {others} for a different keyword."
        else:
            waiting = [p for p in group[1:] if p["status"] not in LIVE]
            rec_text = (f"Give {', '.join(repr(p['title'][:60]) for p in waiting)} a different keyword before it goes live: "
                        f"{keep_name} already targets this search.") if waiting else f"Re-target {others}: {keep_name} is the page for this search."
        keyword = keep["keyword"]
        why = (f"{len(group)} pages target the same search ('{keyword[:80]}', {int(sim * 100)}% keyword overlap), so search engines "
               "have to choose between them and neither ranks as well as one strong page would.")
        data = {"keyword": keyword, "pages": [{k: p[k] for k in ("record", "title", "url", "status", "keyword")} for p in group],
                "action": action, "keep": keep["record"], "recommendation": rec_text, "why": why, "similarity": sim,
                "priority": min(100, 40 + 15 * (len(group) - 1) + (20 if live else 0) + int(sim * 20)),
                "evidence": [{"record": p["record"], "field": p["field"], "value": p["keyword"][:300]} for p in group]}
        out.append(FlowItem(title=f"{len(group)} pages compete for '{keyword[:80]}'", url=keep["url"], summary=rec_text, data=data))
    out.sort(key=lambda it: -it.data["priority"])

    lines = [f"# {call.setting('report_title', '') or 'Keyword cannibalization check'}", ""]
    if not out:
        lines.append(f"No pages compete for the same keyword ({len(pages)} page(s) compared)." if pages else
                     "Nothing to compare yet: no articles, keyword map or site audit in this workspace.")
    else:
        lines.append(f"{len(out)} conflict(s) among {len(pages)} page(s). Fix the top ones first.")
        for it in out:
            d = it.data
            lines += ["", f"## {it.title} ({d['action']})", d["recommendation"], d["why"],
                      *[f"- {p['title'][:80]} ({p['status']})" + (f": {p['url']}" if p.get("url") else "") for p in d["pages"]]]
    lines += ["", "Nothing was changed on your site. Each fix is a recommendation for you to review."]
    call.output("report", "\n".join(lines))
    await call.log(f"Cannibalization check: {len(out)} conflict(s) among {len(pages)} page(s)")
    return out
