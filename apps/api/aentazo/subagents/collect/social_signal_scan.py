"""social_signal_scan: finds public posts that show buying intent. Reads the public RSS/Atom feeds in `social_feeds`
(or, with no feeds, a web search per `signal_keywords`), and keeps a post only when it matches at least
`signal_min_matches` of the keywords (all intent-phrase posts when no keywords are set). Rules, not a model, decide the
intent: high = enough keywords and two intent phrases (or two keywords and one phrase), medium = one phrase, low = keywords
only. Only the post url, title, snippet and platform are kept: never author names or profile data. De-duplicated by
canonical URL (signal_id = stable hash), capped, saved into `signals_dataset`. Incoming items pass through unchanged."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from urllib.parse import urlsplit

from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem
from aentazo.queue.jobs import RetryableError
from aentazo.services.canonical import canonicalize
from aentazo.services.feeds import FeedParseError
from aentazo.services.fetcher import FetchError
from aentazo.services.text import normalize_space, sha256

INTENT_PHRASES = ("looking for", "recommend", "need a", "need an", "any suggestions", "any suggestion", "hiring",
                  "alternative to", "alternatives to", "can anyone suggest", "who can help", "in the market for")
MAX_SIGNALS = 200
PER_FEED = 30
SNIPPET_CHARS = 300


def _count(terms: list[str], text: str) -> list[str]:
    return [t for t in terms if re.search(rf"(?<!\w){re.escape(t)}(?!\w)", text)]


def classify_post(title: str, summary: str, keywords: list[str], min_matches: int) -> tuple[str, list[str]] | None:
    """(intent, matched keywords) or None when the post is not a signal. Pure and deterministic."""
    text = normalize_space(f"{title} {summary}").lower()
    hits = _count([k.lower() for k in keywords], text)
    phrases = _count(list(INTENT_PHRASES), text)
    if keywords:
        if len(hits) < max(1, min_matches):
            return None
    elif not phrases:
        return None
    if len(phrases) >= 2 or (len(hits) >= 2 and phrases):
        return "high", hits
    if phrases:
        return "medium", hits
    return "low", hits


def signal_id(url: str) -> str:
    return "sg_" + sha256(canonicalize(url))[:12]


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    feeds = [str(f).strip() for f in call.setting("social_feeds", []) or [] if str(f).strip()]
    keywords = [str(k).strip() for k in call.setting("signal_keywords", []) or [] if str(k).strip()]
    min_matches = max(1, int(call.setting("signal_min_matches", 1)))
    if not feeds and not keywords:
        await call.log("No social feeds or intent keywords configured: nothing to scan")
        return items
    raw: list[tuple[str, str, str, str]] = []  # url, title, summary, platform
    if feeds:
        for feed in feeds:
            await call.check_cancel()
            try:
                entries = await call.tool("rss.read", summary=lambda r: {"entries": len(r)}, url=feed)
            except (FetchError, FeedParseError, RetryableError, ValueError) as exc:
                await call.log(f"Feed {feed} could not be read: {exc}", "warn")
                continue
            platform = urlsplit(feed).hostname or "feed"
            for e in list(entries or [])[:PER_FEED]:
                raw.append((str(getattr(e, "url", "") or ""), str(getattr(e, "title", "") or ""),
                            str(getattr(e, "summary", "") or ""), platform))
    else:
        for kw in keywords[:5]:
            await call.check_cancel()
            try:
                results = await call.tool("web.search", summary=lambda r: {"results": len(r)}, query=kw, limit=10)
            except (FetchError, RetryableError, ValueError) as exc:
                await call.log(f"Search for '{kw}' failed: {exc}", "warn")
                continue
            for r in results or []:
                url = str(r.get("url") or "")
                raw.append((url, str(r.get("title") or ""), str(r.get("summary") or ""),
                            str(r.get("publisher") or urlsplit(url).hostname or "web")))
    seen = {canonicalize(it.url) for it in items if it.url}
    signals: list[FlowItem] = []
    capped = 0
    for url, title, summary, platform in raw:
        title = normalize_space(title)
        if not url.startswith(("http://", "https://")) or not title:
            continue
        key = canonicalize(url)
        if key in seen:
            continue
        verdict = classify_post(title, summary, keywords, min_matches)
        if verdict is None:
            continue
        seen.add(key)
        if len(signals) >= MAX_SIGNALS:
            capped += 1
            continue
        intent, hits = verdict
        snippet = normalize_space(re.sub(r"<[^>]+>", " ", summary))[:SNIPPET_CHARS]
        data = {"signal_id": signal_id(url), "platform": platform, "url": url, "title": title[:300], "snippet": snippet,
                "matched_keywords": hits, "intent": intent, "found_at": datetime.now(UTC).isoformat(), "status": "new"}
        signals.append(FlowItem(title=title[:300], url=url, summary=snippet or None, text=snippet, source_name=platform,
                                data={**data, "source": "signal"}))
    ds = str(call.setting("signals_dataset", "") or "")
    if ds and signals:
        fields = ("signal_id", "platform", "url", "title", "snippet", "matched_keywords", "intent", "found_at", "status")
        await call.tool("dataset.upsert", summary=lambda c: c, dataset_id=ds,
                        records=[({k: s.data[k] for k in fields}, s.url) for s in signals])
    note = f"{len(signals)} intent post(s) found from {len(raw)} post(s) read"
    if capped:
        note += f"; {capped} more not kept (cap of {MAX_SIGNALS})"
    await call.log(note)
    return [*items, *signals]
