"""rss_read: read the RSS/Atom feeds listed in the `feeds` setting and add one item per entry (title, url, summary,
published_at, source_name), de-duplicated by canonical URL against each other and the incoming items. Incoming items
pass through unchanged. No feeds configured → nothing to do (logged once). Setting: max_feed_items (20 per feed)."""

from __future__ import annotations

from urllib.parse import urlsplit

from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem
from aentazo.queue.jobs import RetryableError
from aentazo.services.canonical import canonicalize
from aentazo.services.feeds import FeedParseError
from aentazo.services.fetcher import FetchError


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    feeds = [str(f).strip() for f in call.setting("feeds", []) or [] if str(f).strip()]
    if not feeds:
        await call.log("No feeds configured: nothing to read")
        return items
    per_feed = max(1, int(call.setting("max_feed_items", 20)))
    seen = {canonicalize(it.url) for it in items if it.url}
    out = list(items)
    added = 0
    for feed in feeds:
        await call.check_cancel()
        try:
            entries = await call.tool("rss.read", summary=lambda r: {"entries": len(r)}, url=feed)
        except (FetchError, FeedParseError, RetryableError, ValueError) as exc:
            await call.log(f"Feed {feed} could not be read: {exc}", "warn")
            continue
        for e in list(entries or [])[:per_feed]:
            url = getattr(e, "url", None)
            title = (getattr(e, "title", "") or "").strip()
            if not url or not title:
                continue
            key = canonicalize(url)
            if key in seen:
                continue
            seen.add(key)
            published = getattr(e, "published_at", None)
            out.append(FlowItem(
                title=title, url=url, summary=(getattr(e, "summary", "") or None), text=getattr(e, "summary", "") or "",
                published_at=published.isoformat() if published is not None else None,
                source_name=getattr(e, "publisher", None) or (urlsplit(feed).hostname or "feed"),
                image_url=getattr(e, "image_url", None), data={"source": "rss", "feed": feed},
            ))
            added += 1
    await call.log(f"{added} new item(s) from {len(feeds)} feed(s)")
    return out
