"""Web Researcher (@self step): turn the Link Collector's search results into a clean reading list.

The team before it (url_collect) searched the web for every `search_queries` line (engine `search_engine`, default the whole web
through the server's SearXNG) and read the `start_urls` websites' links. Here, rules only:

- pages of search engines, social networks, video sites and file downloads are dropped (they hold no rows to extract);
- at most `max_per_site` pages per website are kept, so one big directory cannot crowd out every other source;
- each kept page carries data {url, source (search / links / start), query, site} for the Structured Extractor.

No search result is not an error: the report says what to change (other words, or name a website)."""

from __future__ import annotations

import re
from collections import Counter
from urllib.parse import urlsplit

from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem

SKIP_HOSTS = ("bing.com", "duckduckgo.com", "yahoo.com", "facebook.com", "instagram.com", "twitter.com", "x.com",
              "linkedin.com", "youtube.com", "youtu.be", "pinterest.", "tiktok.com", "reddit.com", "quora.com", "t.me", "whatsapp.com")
SKIP_EXT = (".pdf", ".zip", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".jpg", ".jpeg", ".png", ".gif", ".mp4", ".mp3")


def site_of(url: str) -> str:
    host = (urlsplit(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


GOOGLE_SEARCH = re.compile(r"^(www\.)?google\.[a-z.]+$")  # google.com / google.co.in search pages (news.google.com links are kept)


def skip_reason(url: str) -> str | None:
    host = site_of(url)
    if GOOGLE_SEARCH.match(host) or any(host == h.rstrip(".") or host.endswith("." + h.rstrip(".")) or (h.endswith(".") and h in host + ".")
                                        for h in SKIP_HOSTS):
        return "search engine or social site"
    if urlsplit(url).path.lower().endswith(SKIP_EXT):
        return "a file, not a page"
    return None


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    per_site = max(1, int(call.setting("max_per_site", 5)))
    kept: list[FlowItem] = []
    passthrough: list[FlowItem] = []
    dropped: Counter[str] = Counter()
    per: Counter[str] = Counter()
    for it in items:
        if not it.url:
            passthrough.append(it)
            continue
        why = skip_reason(it.url)
        if why:
            dropped[why] += 1
            continue
        site = site_of(it.url)
        if per[site] >= per_site:
            dropped[f"more than {per_site} pages from one website"] += 1
            continue
        per[site] += 1
        it.data = {**it.data, "url": it.url, "source": str(it.data.get("source") or "search"), "site": site}
        kept.append(it)
    queries = [str(q) for q in call.setting("search_queries", []) or [] if str(q).strip()]
    report = [f"# {call.primary.name}", "", f"- Request: {str(call.setting('request', '') or '').strip() or '(not given)'}",
              f"- Searches: {len(queries)}", f"- Pages to read: **{len(kept)}** from **{len(per)}** website(s)"]
    report += [f"- Dropped ({why}): {n}" for why, n in dropped.items()]
    if per:
        report += ["", "## Websites", ""] + [f"- {s}: {n} page(s)" for s, n in per.most_common(20)]
    if not kept:
        msg = "No pages found: try other words in the searches, or name a website that lists this data"
        call.notes.append(msg)
        report += ["", msg]
    call.output("report", "\n".join(report))
    await call.log(f"{len(kept)} page(s) from {len(per)} website(s) to read" + (f"; dropped {dict(dropped)}" if dropped else ""))
    return passthrough + kept
