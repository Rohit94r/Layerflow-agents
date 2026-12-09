"""url_collect: gather candidate URLs from three public sources, de-duplicated by canonical URL, capped at max_urls.

  start_urls         the listed pages themselves (include_start_pages, default on) + their links (links.collect),
                     filtered by include_patterns / exclude_patterns, same site by default
  search_queries     search results (web.search: Google News RSS by default; search_engine "web" = the whole web through
                     the server's SearXNG, else DuckDuckGo where allowed)
  search_from_items  one search per incoming item (its data.keyword or title); results carry data.for_keyword and
                     data.for_cluster (the item's cluster_id) and the incoming items pass through with data.plan_item;
                     nothing within `search_hours` → one retry over the last year (`widen_search`, default on), so
                     evergreen topics are not dropped for lack of this month's news

Incoming items always pass through first. Collected items: title, url, data {source: start|links|search, ...}."""

from __future__ import annotations

from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem
from aentazo.queue.jobs import RetryableError
from aentazo.services.canonical import canonicalize
from aentazo.services.feeds import FeedParseError
from aentazo.services.fetcher import FetchError

WIDE_HOURS = 24 * 365


def _list(call: AgentCall, key: str) -> list[str]:
    return [str(v).strip() for v in call.setting(key, []) or [] if str(v).strip()]


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    cap = max(1, int(call.setting("max_urls", 30)))
    per_query = max(1, int(call.setting("results_per_query", 5)))
    same_site = bool(call.setting("same_site", True))
    include, exclude = _list(call, "include_patterns"), _list(call, "exclude_patterns")
    region, language = str(call.setting("region", "IN")), str(call.setting("language", "en"))
    hours = int(call.setting("search_hours", 720))
    from_items = bool(call.setting("search_from_items", False))
    widen = bool(call.setting("widen_search", True))
    engine = str(call.setting("search_engine", "google_news") or "google_news")

    seen = {canonicalize(it.url) for it in items if it.url}
    collected: list[FlowItem] = []
    skipped = 0

    def add(url: str | None, title: str | None, data: dict, **fields) -> None:
        nonlocal skipped
        if not url or not url.startswith(("http://", "https://")):
            return
        key = canonicalize(url)
        if key in seen:
            return
        if len(collected) >= cap:
            skipped += 1
            return
        seen.add(key)
        collected.append(FlowItem(title=(title or "").strip() or url, url=url, data=data, **fields))

    for start in _list(call, "start_urls"):
        await call.check_cancel()
        try:
            page = await call.tool("web.fetch", summary=lambda r: {"status": r.status, "bytes": r.size}, url=start, robots=True)
        except (FetchError, RetryableError) as exc:
            await call.log(f"Start page {start} could not be read: {exc}", "warn")
            continue
        call.scratch.setdefault("html", {})[start] = page.text
        call.scratch.setdefault("status", {})[start] = page.status
        if call.setting("include_start_pages", True):
            add(start, None, {"source": "start", "found_on": start})
        links = await call.tool("links.collect", summary=lambda r: {"links": len(r)}, html=page.text, url=page.final_url or start,
                                same_site=same_site, include=include, exclude=exclude)
        for url, text in links:
            add(url, text, {"source": "links", "found_on": start})

    web_fallback = bool(call.setting("web_fallback", True))

    async def search(query: str, extra: dict, window: int | None = None, use: str | None = None) -> int:
        before = len(collected)
        try:
            results = await call.tool("web.search", summary=lambda r: {"results": len(r)}, query=query, region=region,
                                      language=language, hours=window or hours, limit=per_query, engine=use or engine)
        except (FetchError, FeedParseError, RetryableError, ValueError) as exc:
            await call.log(f"Search '{query}' failed: {exc}", "warn")
            return 0
        for r in results or []:
            add(r.get("url"), r.get("title"), {"source": "search", "query": query, **extra},
                summary=r.get("summary") or None, published_at=r.get("published_at"), source_name=r.get("publisher"))
        return len(collected) - before

    for q in _list(call, "search_queries"):
        await call.check_cancel()
        await search(q, {})

    out: list[FlowItem] = []
    for it in items:
        if from_items:
            it.data["plan_item"] = True
            q = str(it.data.get("keyword") or it.title or "").strip()
            if q:
                await call.check_cancel()
                extra = {"for_keyword": q, "for_cluster": it.data.get("cluster_id")}
                if not await search(q, extra) and widen and hours < WIDE_HOURS and len(collected) < cap:
                    # Evergreen topics rarely have news this month: look back a year before giving the topic up.
                    if n := await search(q, extra, WIDE_HOURS):
                        await call.log(f"No recent news for '{q}': {n} source(s) found in the last year instead")
                    elif web_fallback and engine == "google_news" and len(collected) < cap:
                        # Product and how-to topics are rarely news: search the whole web (the server's own SearXNG).
                        if n := await search(q, {**extra, "web": True}, use="web"):
                            await call.log(f"No news for '{q}': {n} web source(s) found instead")
        out.append(it)
    if skipped:
        await call.log(f"{skipped} more URL(s) found but not kept: the max_urls budget ({cap}) was reached", "warn")
    await call.log(f"{len(collected)} URL(s) collected")
    return out + collected
