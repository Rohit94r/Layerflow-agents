"""html_extract: turn each page into clean text — main text, title, date, lead image, site name, H1 and word count —
with the article extractor behind the `html.extract` tool. HTML comes from the team's scratch space (page_fetch) or
is fetched here. Hidden prompt-injection text is stripped by the extractor and the item flagged. Paywalled pages keep
only their summary. Items without a URL, failed fetches and passthrough items are left unchanged."""

from __future__ import annotations

from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem
from aentazo.queue.jobs import RetryableError
from aentazo.services.fetcher import FetchError
from aentazo.services.htmlmeta import parse_page
from aentazo.services.text import truncate_words, word_count


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    cache = call.scratch.setdefault("html", {})
    done = 0
    for it in items:
        if not it.url or it.data.get("passthrough") or it.data.get("fetched") is False:
            continue
        await call.check_cancel()
        html = cache.get(it.url) or cache.get(it.data.get("final_url") or "")
        url = it.data.get("final_url") or it.url
        if html is None:
            try:
                res = await call.tool("web.fetch", summary=lambda r: {"status": r.status, "bytes": r.size}, url=it.url, robots=True)
            except (FetchError, RetryableError) as exc:
                await call.log(f"Could not read {it.url}: {exc}", "warn")
                it.data.update(fetched=False, fetch_error=str(exc)[:300])
                call.flag(it, "fetch_failed")
                continue
            html, url = res.text, res.final_url or it.url
            cache[it.url] = html
        ex = await call.tool("html.extract", summary=lambda e: {"words": e.word_count}, html=html, url=url)
        meta = parse_page(html, url)
        if ex.injection_flags:
            call.flag(it, "prompt_injection_stripped")
        if ex.paywalled:
            it.data["paywalled"] = True
            await call.log(f"Paywalled, kept the summary only: {it.url}", "warn")
        elif ex.text and word_count(ex.text) >= max(20, word_count(it.text)):
            it.text = ex.text
        if not it.title or it.title == it.url:
            # The article extractor reports the H1 as its "title"; use the page's <title> instead so a
            # heading never clobbers a meaningful source title (or the original URL).
            it.title = meta.title or (ex.title if ex.title not in meta.h1 else None) or it.title
        if not it.summary and it.text:
            it.summary = truncate_words(it.text, 280, ellipsis=True)
        it.image_url = it.image_url or ex.og_image
        if not it.published_at and ex.published_at:
            it.published_at = ex.published_at.isoformat()
        it.source_name = it.source_name or ex.sitename
        it.data.update(word_count=int(ex.word_count or word_count(it.text)), h1=meta.h1[0] if meta.h1 else None, lang=ex.lang,
                       canonical=ex.canonical or meta.canonical)
        done += 1
    await call.log(f"Extracted text from {done} page(s)")
    return items
