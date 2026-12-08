"""Deep Crawler (@self step): a polite breadth-first crawl from start URLs and/or the sitemap.

Every request goes through `web.fetch` with robots.txt on, so the fetcher's per-domain rate limit, size cap and SSRF guard always
apply; a URL robots.txt disallows is recorded as blocked, never fetched. Pages are visited level by level (depth 0 = the seeds)
down to `max_depth`, at most `max_pages` in total. Links are kept when they are on the same site (`same_site`), match
`include_patterns` (when set) and not `exclude_patterns`; with `follow_pagination` the next page of a list (rel=next, "Next",
?page=N+1) is followed at the same depth, so a catalogue is not cut off by the depth limit. Seeds and pagination links are
exempt from `include_patterns`.

One record per page tried (also the failed ones, with their status and error) goes to the crawl dataset: url, depth, status, title,
h1, meta description, word count, links out, found on, fetched at, content fingerprint, duplicate_of. Pages that loaded come out as
items for the next step (the Structured Extractor, an image collector); failures are in the report and the dataset. Nothing is
dropped silently: URLs found beyond the page budget are counted in the log."""

from __future__ import annotations

from collections import Counter, deque
from typing import Any

from aentazo.core.db import utcnow
from aentazo.harness.context import AgentCall
from aentazo.platform.extract import parse_html
from aentazo.platform.flow import FlowItem
from aentazo.platform.webparse import keep_url, next_page, page_links
from aentazo.queue.jobs import RetryableError
from aentazo.scraper import discover
from aentazo.scraper.text import fingerprint, visible_lines
from aentazo.services.fetcher import FetchError
from aentazo.services.htmlmeta import parse_page

FLUSH_EVERY = 100
HTML_TYPES = ("text/html", "application/xhtml")


def _list(call: AgentCall, key: str) -> list[str]:
    return [str(v).strip() for v in call.setting(key, []) or [] if str(v).strip()]


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    max_depth = min(5, max(0, int(call.setting("max_depth", 2))))
    max_pages = min(2000, max(1, int(call.setting("max_pages", 100))))
    same_site = bool(call.setting("same_site", True))
    pagination = bool(call.setting("follow_pagination", True))
    include, exclude = _list(call, "include_patterns"), _list(call, "exclude_patterns")
    dataset = str(call.setting("crawl_dataset", "") or "")

    queue: deque[tuple[str, int, str]] = deque()
    seen: set[str] = set()

    def enqueue(url: str, depth: int, found_on: str) -> bool:
        k = discover.key(url)
        if k in seen or not url.startswith(("http://", "https://")):
            return False
        seen.add(k)
        queue.append((url, depth, found_on))
        return True

    seeds = [u for u in _list(call, "start_urls") if u.startswith(("http://", "https://"))]
    seeds += [it.url for it in items if it.url and not it.data.get("passthrough")]
    for u in seeds:
        enqueue(u, 0, "start")
    if call.setting("use_sitemap", False):
        site = str(call.setting("site_url", "") or "").strip() or (seeds[0] if seeds else "") or call.site_url()
        if site:
            try:
                for u in await discover.sitemap_urls(call, site, max_pages):
                    if keep_url(u, include, exclude):
                        enqueue(u, 0, "sitemap")
            except (FetchError, RetryableError) as exc:
                await call.log(f"Sitemap of {site} could not be read: {exc}", "warn")
        else:
            call.notes.append("Sitemap requested but there is no website: set the website URL or a start URL")
    if not queue:
        call.notes.append("Nothing to crawl: add start URLs, or switch the sitemap on and set the website URL")
        await call.log("Nothing to crawl", "warn")
        return []
    hosts = {discover.host(u) for u, _d, _f in queue}

    records: list[tuple[dict[str, Any], str]] = []
    out: list[FlowItem] = []
    statuses: Counter[str] = Counter()
    depths: Counter[int] = Counter()
    by_fp: dict[str, str] = {}
    problems: list[str] = []
    saved = {"created": 0, "updated": 0}
    visited = 0
    deferred: set[str] = set()

    async def flush() -> None:
        if dataset and records:
            res = await call.tool("dataset.upsert", summary=lambda r: dict(r), dataset_id=dataset, records=list(records))
            saved["created"] += res.get("created", 0)
            saved["updated"] += res.get("updated", 0)
        records.clear()

    while queue and visited < max_pages:
        url, depth, found_on = queue.popleft()
        await call.check_cancel()
        await call.rctx.agent_ctx.beat()
        visited += 1
        now = utcnow().isoformat(timespec="seconds")
        rec: dict[str, Any] = {"url": url, "depth": depth, "status": None, "title": None, "h1": None, "meta_description": None, "word_count": 0,
                               "links_out": 0, "found_on": found_on, "fetched_at": now, "fingerprint": None, "duplicate_of": None,
                               "canonical": None, "error": None}
        try:
            res = await call.tool("web.fetch", summary=lambda r: {"status": r.status, "bytes": r.size}, url=url, robots=True)
        except (FetchError, RetryableError) as exc:
            kind = getattr(exc, "kind", None)
            rec.update(status=getattr(exc, "status", None), error=("blocked by robots.txt" if kind == "robots" else str(exc)[:200]))
            statuses["blocked by robots.txt" if kind == "robots" else str(rec["status"] or "error")] += 1
            problems.append(f"{url}: {rec['error']} (found on {found_on})")
            records.append((rec, url))
            continue
        rec["status"] = res.status
        statuses[str(res.status)] += 1
        depths[depth] += 1
        final = res.final_url or url
        seen.add(discover.key(final))
        if res.content_type and not res.content_type.startswith(HTML_TYPES):
            rec["error"] = f"not an HTML page ({res.content_type})"
            records.append((rec, url))
            continue
        meta = parse_page(res.text, final)
        tree = parse_html(res.text)
        lines = visible_lines(res.text)
        rec.update(title=meta.title, h1=meta.h1[0] if meta.h1 else None, meta_description=meta.meta_description, word_count=meta.word_count,
                   links_out=len(page_links(tree, final, same_site=False)), canonical=meta.canonical)
        if lines and meta.word_count >= 20:
            rec["fingerprint"] = fingerprint(lines)
            first = by_fp.setdefault(rec["fingerprint"], url)
            rec["duplicate_of"] = first if first != url else None
        records.append((rec, url))
        out.append(FlowItem(title=meta.title or url, url=url, data={**rec, "final_url": final, "source_url": url}))

        if pagination:  # first, so the next page keeps the depth of its list instead of being found as an ordinary link
            nxt = next_page(tree, final)
            if nxt and (not same_site or discover.host(nxt) in hosts) and keep_url(nxt, [], exclude):
                enqueue(nxt, depth, url)
        if depth < max_depth:
            for link, _text in page_links(tree, final, same_site=same_site):
                if same_site and discover.host(link) not in hosts:
                    continue
                if not keep_url(link, include, exclude):
                    continue
                if discover.key(link) in seen:
                    continue
                if visited + len(queue) >= max_pages:
                    deferred.add(discover.key(link))
                    continue
                enqueue(link, depth + 1, url)
        if len(records) >= FLUSH_EVERY:
            await flush()
    left = len(queue) + len(deferred)
    await flush()

    if left:
        await call.log(f"{left} more URL(s) found but not crawled: the page budget ({max_pages}) was reached", "warn")
        call.notes.append(f"{left} URL(s) were found but not crawled (max_pages = {max_pages})")
    if not dataset:
        call.notes.append("No crawl dataset configured: the pages are on this run only")
    bad = sum(n for s, n in statuses.items() if s.isdigit() and int(s) >= 400)
    lines_md = [f"# {call.primary.name}", "", f"- Pages tried: **{visited}** (depth limit {max_depth}, page limit {max_pages})",
                f"- Loaded: **{len(out)}** · broken or refused: **{visited - len(out)}**",
                "- Status codes: " + (", ".join(f"{s} × {n}" for s, n in sorted(statuses.items())) or "none"),
                "- Pages per depth: " + (", ".join(f"{d}: {n}" for d, n in sorted(depths.items())) or "none")]
    dups = [i for i in out if i.data.get("duplicate_of")]
    if dups:
        lines_md.append(f"- Pages with the same content as an earlier page: **{len(dups)}**")
    if dataset:
        lines_md.append(f"- Crawl dataset: {saved['created']} new, {saved['updated']} updated")
    if problems:
        lines_md += ["", "## Pages that could not be read", ""] + [f"- {p}" for p in problems[:30]]
        if len(problems) > 30:
            lines_md.append(f"- … and {len(problems) - 30} more (see the dataset)")
    call.output("report", "\n".join(lines_md))
    call.shared["crawl"] = {"pages": visited, "loaded": len(out), "broken": bad, "max_depth": max_depth}
    await call.log(f"Crawled {visited} page(s): {len(out)} loaded, {visited - len(out)} failed or refused")
    return out
