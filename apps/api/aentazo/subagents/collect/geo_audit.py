"""geo_audit: is the site ready for answer engines? Deterministic, from what the crawl already fetched plus robots.txt.

Site level: which AI crawlers robots.txt allows. Each claim is judged by its own bot only (OAI-SearchBot decides ChatGPT
Search, not GPTBot; Claude-SearchBot decides Claude search, not ClaudeBot; Google-Extended never affects Google Search).
`llms.txt` is listed for information only: Google says it is not needed and it carries no weight here.
Page level: is the main text in the raw HTML (many AI crawlers do not run JavaScript), author and date signals, structured
data types, question headings, lists/tables and a 0-100 readiness score (a heuristic, never a ranking prediction).
Rows are saved to the GEO audit dataset (Excel-ready). Items pass through unchanged. Ideas adapted from claude-seo's
seo-geo skill (MIT); see docs/platform/seo-playbooks.md."""

from __future__ import annotations

import json
import re

from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem
from aentazo.queue.jobs import RetryableError
from aentazo.seo.geo import QUESTION_HEAD, robots_access, server_rendered
from aentazo.services.fetcher import FetchError

JSONLD = re.compile(r'(?is)<script[^>]+application/ld\+json[^>]*>(.*?)</script>')


def schema_types(html: str) -> list[str]:
    out: list[str] = []

    def walk(node) -> None:
        if isinstance(node, list):
            for n in node:
                walk(n)
        elif isinstance(node, dict):
            t = node.get("@type")
            out.extend([t] if isinstance(t, str) else [x for x in (t or []) if isinstance(x, str)])
            for v in node.values():
                if isinstance(v, list | dict):
                    walk(v)

    for m in JSONLD.finditer(html or ""):
        try:
            walk(json.loads(m.group(1)))
        except ValueError:
            continue
    return list(dict.fromkeys(out))


def page_row(url: str, html: str) -> dict:
    ssr, words = server_rendered(html)
    low = (html or "").lower()
    heads = [re.sub(r"<[^>]+>", " ", h).strip() for h in re.findall(r"(?is)<h2[^>]*>(.*?)</h2>", html or "")]
    types = schema_types(html)
    author = bool(re.search(r'(?i)rel=["\']author|name=["\']author|itemprop=["\']author|"author"\s*:', html or ""))
    dated = bool(re.search(r'(?i)<time\b|article:(published|modified)_time|"date(Published|Modified)"', html or ""))
    structured = bool(re.search(r"(?i)<(ul|ol|table)\b", low))
    checks = [("Main text is in the raw HTML", ssr, 30), ("Author is shown", author, 15), ("Publish or update date is shown", dated, 15),
              ("Structured data present", bool(types), 15), ("Question-style headings", any(QUESTION_HEAD.match(h) for h in heads), 10),
              ("Lists or tables for scannable facts", structured, 10), ("Enough text to answer (300+ words)", words >= 300, 5)]
    score = sum(w for _, ok, w in checks if ok)
    missing = [lbl for lbl, ok, _ in checks if not ok]
    return {"key": f"page|{url}", "kind": "page", "name": url, "score": score, "status": "ok" if score >= 70 else ("weak" if score >= 40 else "poor"),
            "details": f"{words} words; schema: {', '.join(types[:5]) or 'none'}", "recommendation": ("Add: " + "; ".join(missing[:3])) if missing else "Ready"}


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    site = call.site_url()
    dataset = call.setting("geo_dataset", "")
    rows: list[dict] = []
    if site:
        robots = None
        for path in ("/robots.txt",):
            try:
                res = await call.tool("web.fetch", summary=lambda r: {"status": r.status, "bytes": r.size}, url=site + path, robots=False, plain_text=True)
                robots = res.text if res.status < 400 else None
            except (FetchError, RetryableError):
                robots = None
        for r in robots_access(robots):
            ok = r["allowed"]
            rows.append({"key": f"crawler|{r['bot']}", "kind": "crawler", "name": r["bot"], "score": 100 if ok else 0,
                         "status": "allowed" if ok else "blocked", "details": r["governs"],
                         "recommendation": r["advice"] if r["search_bot"] else ("Allowed." if ok else "Blocked (a licensing choice, no effect on search).")})
        try:
            ll = await call.tool("web.fetch", summary=lambda r: {"status": r.status, "bytes": r.size}, url=site + "/llms.txt", robots=False, plain_text=True)
            has_llms = ll.status < 400 and bool(ll.text)
        except (FetchError, RetryableError):
            has_llms = False
        rows.append({"key": "info|llms.txt", "kind": "info", "name": "/llms.txt", "score": None, "status": "present" if has_llms else "absent",
                     "details": "Optional community file; Google does not use it", "recommendation": "No action needed for Google Search"})
    for url, html in list((call.scratch.get("html") or {}).items())[: int(call.setting("geo_pages", 40))]:
        rows.append(page_row(url, html))
    pages = [r for r in rows if r["kind"] == "page"]
    blocked = [r["name"] for r in rows if r["kind"] == "crawler" and r["status"] == "blocked" and r["name"] in ("Googlebot", "OAI-SearchBot", "Claude-SearchBot", "PerplexityBot")]
    call.shared["geo"] = {"pages": len(pages), "average": round(sum(p["score"] for p in pages) / len(pages)) if pages else None,
                          "search_bots_blocked": blocked, "poor_pages": sum(1 for p in pages if p["status"] == "poor")}
    if dataset and rows:
        await call.tool("dataset.upsert", summary=lambda r: dict(r), dataset_id=dataset, records=[(r, site or r["name"]) for r in rows])
    if blocked:
        call.notes.append("robots.txt blocks search crawlers: " + ", ".join(blocked))
    await call.log(f"GEO audit: {len(pages)} page(s), {len(blocked)} search crawler(s) blocked")
    return items
