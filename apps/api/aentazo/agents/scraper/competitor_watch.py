"""Competitor Content Watch (@self step): which posts did the competitors publish that we have not seen?

For every site in `competitor_sites` (a site URL, or a feed URL directly) it reads the feeds the site announces (link rel=alternate,
else /feed, /rss.xml, /feed.xml, /atom.xml) and, when `use_sitemap` is on, the sitemap's post-like URLs (`include_patterns` when set,
else paths such as /blog/, /news/, /article/ or a year). Feed entries bring a title and a date; sitemap URLs get their title (and date)
from the page itself, up to `max_title_fetches` per site per run (the rest use the URL's words, marked title_source = url). Pages are
read with robots.txt on; feeds and sitemaps are published for crawlers.

Seen posts live in the posts dataset. A post is NEW when its URL is not there. The first run for a competitor is a baseline: everything
is recorded as seen and only posts dated within `topic_days` become topics. New posts are written to the posts dataset and each one
becomes a row in the competitor-topics dataset (key = the cleaned title, lower-cased), which the SEO room's Topic Finder can read as
`search_queries`. Deterministic: no model."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from aentazo.core.db import utcnow
from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem
from aentazo.platform.webparse import keep_url
from aentazo.queue.jobs import RetryableError
from aentazo.scraper import discover, posts
from aentazo.services.feeds import FeedParseError
from aentazo.services.fetcher import FetchError


def _list(call: AgentCall, key: str) -> list[str]:
    return [str(v).strip() for v in call.setting(key, []) or [] if str(v).strip()]


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    sites = [s for s in _list(call, "competitor_sites") if s.startswith(("http://", "https://"))]
    if not sites:
        call.notes.append("No competitor sites configured: add the sites (or feed URLs) to watch")
        await call.log("No competitor sites configured", "warn")
        return []
    posts_ds = str(call.setting("posts_dataset", "") or "")
    topics_ds = str(call.setting("topics_dataset", "") or "")
    max_posts = max(1, int(call.setting("max_posts", 200)))
    max_titles = max(0, int(call.setting("max_title_fetches", 20)))
    topic_days = max(1, int(call.setting("topic_days", 30)))
    include, exclude = _list(call, "include_patterns"), _list(call, "exclude_patterns")
    use_sitemap = bool(call.setting("use_sitemap", True))

    seen_by_site: dict[str, set[str]] = {}
    if posts_ds:
        try:
            rows = await call.tool("dataset.query", summary=lambda r: {"rows": len(r)}, dataset_id=posts_ds, limit=5000)
        except (ValueError, RetryableError) as exc:
            rows = []
            await call.log(f"Seen posts could not be read, every post looks new: {exc}", "warn")
        for r in rows:
            seen_by_site.setdefault(str(r.get("competitor") or ""), set()).add(discover.key(str(r.get("url") or r.get("key") or "")))
    else:
        call.notes.append("No posts dataset configured: nothing is remembered, every post looks new")

    now = utcnow()
    stamp = now.isoformat(timespec="seconds")
    post_records: list[tuple[dict[str, Any], str]] = []
    topic_records: list[tuple[dict[str, Any], str]] = []
    out: list[FlowItem] = []
    summary: list[str] = []
    for site in sites:
        await call.check_cancel()
        base, name = discover.origin(site), discover.host(site)
        found: dict[str, dict[str, Any]] = {}

        def add(url: str, title: str | None, published: str | None, source: str, found: dict[str, dict[str, Any]] = found) -> None:
            k = discover.key(url)
            if k not in found and url.startswith(("http://", "https://")) and keep_url(url, [], exclude):
                found[k] = {"url": url, "title": title, "published_at": published, "source": source, "title_source": "feed" if title else None}

        feeds: list[str] = [site] if posts.looks_like_feed(site) else []
        if not feeds:
            try:
                home = await call.tool("web.fetch", summary=lambda r: {"status": r.status}, url=base + "/", robots=True)
                feeds = posts.feed_links(home.text, home.final_url or base + "/")[:2]
            except (FetchError, RetryableError) as exc:
                await call.log(f"{base}/ could not be read: {exc}", "warn")
        candidates = feeds or [base + p for p in posts.FEED_PATHS]
        for feed in candidates:
            try:
                entries = await call.tool("rss.read", summary=lambda r: {"entries": len(r)}, url=feed)
            except (FetchError, FeedParseError, RetryableError, ValueError):
                continue
            for e in list(entries or [])[:max_posts]:
                pub = getattr(e, "published_at", None)
                if getattr(e, "url", None):
                    add(e.url, (getattr(e, "title", "") or "").strip() or None, pub.isoformat() if pub else None, "feed")
            if found and not feeds:
                break  # a guessed feed path that works is enough
        if use_sitemap and not posts.looks_like_feed(site):
            try:
                urls = await discover.sitemap_urls(call, base, 1000)
            except (FetchError, RetryableError) as exc:
                urls = []
                await call.log(f"Sitemap of {base} could not be read: {exc}", "warn")
            for u in urls:
                if (not include or keep_url(u, include, [])) and posts.is_post_url(u, include):
                    add(u, None, None, "sitemap")
        if not found:
            call.notes.append(f"{name}: no feed or post URLs found")
            summary.append(f"- {name}: nothing found")
            continue

        seen = seen_by_site.get(name, set())
        first_run = not seen
        new = [p for k, p in found.items() if k not in seen]
        fetched = 0
        for p in new:
            if p["title"] and p["published_at"]:
                continue
            if fetched < max_titles:
                fetched += 1
                try:
                    res = await call.tool("web.fetch", summary=lambda r: {"status": r.status}, url=p["url"], robots=True)
                    meta = posts.page_post(res.text)
                    p["title"] = p["title"] or meta["title"]
                    p["published_at"] = p["published_at"] or meta["published_at"]
                    p["title_source"] = p["title_source"] or ("page" if meta["title"] else None)
                except (FetchError, RetryableError):
                    pass
            if not p["title"]:
                p["title"], p["title_source"] = posts.slug_title(p["url"]), "url"
        unfetched = sum(1 for p in new if p["title_source"] == "url")
        if unfetched:
            await call.log(f"{name}: {unfetched} post title(s) taken from the URL (max_title_fetches = {max_titles})", "warn")
        topics = 0
        for p in new:
            published = posts.parse_date(p["published_at"])
            topic = posts.clean_topic(p["title"], name)
            makes_topic = bool(topic) and (not first_run or (published is not None and now - published <= timedelta(days=topic_days)))
            post_records.append(({"url": p["url"], "title": p["title"], "published_at": p["published_at"] or "", "competitor": name,
                                  "source": p["source"], "title_source": p["title_source"] or "", "first_seen_at": stamp,
                                  "topic": topic if makes_topic else ""}, p["url"]))
            if makes_topic:
                topics += 1
                topic_records.append(({"keyword": topic, "competitor": name, "source_url": p["url"], "published_at": p["published_at"] or "",
                                       "found_at": stamp, "status": "new"}, p["url"]))
            if not first_run:
                out.append(FlowItem(title=p["title"], url=p["url"], published_at=p["published_at"], source_name=name,
                                    data={"url": p["url"], "competitor": name, "source": p["source"], "topic": topic if makes_topic else "",
                                          "source_url": p["url"]}))
        summary.append(f"- {name}: {len(found)} post(s) known, **{len(new)} new**" + (" (first run: baseline)" if first_run else "")
                       + f", {topics} topic(s)")

    if posts_ds and post_records:
        await call.tool("dataset.upsert", summary=lambda r: dict(r), dataset_id=posts_ds, records=post_records)
    if topics_ds and topic_records:
        await call.tool("dataset.upsert", summary=lambda r: dict(r), dataset_id=topics_ds, records=topic_records)
    elif topic_records:
        call.notes.append("No competitor-topics dataset configured: the topics are on this run only")
    report = [f"# {call.primary.name}", "", *summary, "", f"New topics for the SEO room: **{len(topic_records)}**"]
    if out:
        report += ["", "## New posts", ""] + [f"- [{i.title[:90]}]({i.url}) ({i.source_name})" for i in out[:50]]
    call.output("report", "\n".join(report))
    await call.log(f"{len(post_records)} new post(s), {len(topic_records)} topic(s) from {len(sites)} site(s)")
    return out
