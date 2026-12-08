"""url_source: decide which pages a team reads when it was not handed any.

Pages that already arrive as items (a crawl, a previous step) win and pass through untouched. Otherwise the pages come from,
in this order, the `start_urls` setting, the website's sitemap (`use_sitemap`, for `site_url` or the first start URL's site) and
the URLs of a dataset (`source_dataset`: a crawl table, a watch list). Settings: include_patterns / exclude_patterns (sitemap and
dataset URLs only: pages you listed yourself are always read), max_pages (the cap, logged when it bites).

Output: the incoming items plus one item per page (title = url, data {url, source}). Nothing to read is not an error: the room starts
empty, so the step says what is missing and the run goes on."""

from __future__ import annotations

from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem
from aentazo.platform.webparse import keep_url
from aentazo.queue.jobs import RetryableError
from aentazo.scraper import discover
from aentazo.services.fetcher import FetchError


def _list(call: AgentCall, key: str) -> list[str]:
    return [str(v).strip() for v in call.setting(key, []) or [] if str(v).strip()]


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    incoming = [it for it in items if it.url and not it.data.get("passthrough")]
    if incoming:
        await call.log(f"{len(incoming)} page(s) arrived from the previous step; the page settings are not used")
        return items
    limit = max(1, int(call.setting("max_pages", 50)))
    include, exclude = _list(call, "include_patterns"), _list(call, "exclude_patterns")
    found: list[tuple[str, str]] = []

    starts = [u for u in _list(call, "start_urls") if u.startswith(("http://", "https://"))]
    found += [(u, "start") for u in starts]
    for bad in [u for u in _list(call, "start_urls") if not u.startswith(("http://", "https://"))]:
        call.notes.append(f"'{bad}' is not an http(s) URL and was skipped")

    if call.setting("use_sitemap", False):
        site = str(call.setting("site_url", "") or "").strip() or (starts[0] if starts else "") or call.site_url()
        if site:
            try:
                urls = await discover.sitemap_urls(call, site, limit)
            except (FetchError, RetryableError) as exc:
                urls = []
                await call.log(f"Sitemap of {site} could not be read: {exc}", "warn")
            found += [(u, "sitemap") for u in urls if keep_url(u, include, exclude)]
            if not urls:
                call.notes.append(f"{site} has no readable sitemap")
        else:
            call.notes.append("Sitemap requested but there is no website: set the website URL")

    dataset = str(call.setting("source_dataset", "") or "")
    if dataset:
        try:
            rows = await call.tool("dataset.query", summary=lambda r: {"rows": len(r)}, dataset_id=dataset, limit=limit * 2)
        except (ValueError, RetryableError) as exc:
            rows = []
            await call.log(f"Source dataset could not be read: {exc}", "warn")
        for r in rows:
            url = str(r.get("url") or r.get("source_url") or r.get("key") or "")
            status = r.get("status")
            if not url.startswith(("http://", "https://")) or r.get("error") or (isinstance(status, int | float) and status >= 400):
                continue
            if keep_url(url, include, exclude):
                found.append((url, "dataset"))

    seen: set[str] = set()
    out: list[FlowItem] = []
    dropped = 0
    for url, source in found:
        k = discover.key(url)
        if k in seen:
            continue
        seen.add(k)
        if len(out) >= limit:
            dropped += 1
            continue
        out.append(FlowItem(title=url, url=url, data={"url": url, "source": source}))
    if dropped:
        await call.log(f"{dropped} more page(s) found but not kept: the max_pages budget ({limit}) was reached", "warn")
    if not out:
        call.notes.append("No pages to read: add pages to the settings, switch the sitemap on or pick a source dataset")
        await call.log("No pages to read", "warn")
    else:
        await call.log(f"{len(out)} page(s) to read ({', '.join(sorted({s for _, s in found}))})")
    return items + out
