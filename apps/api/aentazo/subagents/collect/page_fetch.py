"""page_fetch: fetch every item's page politely (robots.txt, per-domain rate limit, size cap via the shared
fetcher), keep the HTML in the team's scratch space for the next steps and record what happened on the item.

    call.scratch["html"][url]   = page HTML       call.scratch["status"][url] = HTTP status
    item.data: http_status, final_url, content_type, fetched (bool), fetch_error, blocked_by_robots

A page that fails stays in the flow (flag `fetch_failed`) so auditors can report it; nothing is retried here beyond
the tool's own retry policy. Items marked data.passthrough (not site pages) and items without a URL are left alone.
Setting: max_pages (default 50) — pages beyond it are dropped with a log line, never silently."""

from __future__ import annotations

from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem
from aentazo.queue.jobs import RetryableError
from aentazo.services.fetcher import FetchError


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    limit = max(1, int(call.setting("max_pages", 50)))
    html = call.scratch.setdefault("html", {})
    status = call.scratch.setdefault("status", {})
    out: list[FlowItem] = []
    fetched = failed = dropped = 0
    for it in items:
        if not it.url or it.data.get("passthrough"):
            out.append(it)
            continue
        if fetched + failed >= limit:
            dropped += 1
            continue
        await call.check_cancel()
        if it.url in html:  # already fetched earlier in this team run (e.g. the home page by sitemap_read)
            it.data.update(http_status=status.get(it.url), final_url=it.url, fetched=True)
            fetched += 1
            out.append(it)
            continue
        try:
            res = await call.tool("web.fetch", summary=lambda r: {"status": r.status, "bytes": r.size}, url=it.url, robots=True)
        except (FetchError, RetryableError) as exc:
            failed += 1
            code = getattr(exc, "status", None)
            kind = getattr(exc, "kind", None)
            status[it.url] = code
            it.data.update(fetched=False, http_status=code, final_url=None, content_type=None, fetch_error=str(exc)[:300],
                           blocked_by_robots=kind == "robots")
            call.flag(it, "fetch_failed")
            out.append(it)
            continue
        fetched += 1
        html[it.url] = res.text
        status[it.url] = res.status
        if res.final_url and res.final_url != it.url:
            html[res.final_url] = res.text
            status[res.final_url] = res.status
        it.data.update(http_status=res.status, final_url=res.final_url or it.url, content_type=res.content_type, fetched=True,
                       bytes=res.size)
        out.append(it)
    if dropped:
        await call.log(f"{dropped} page(s) not fetched: the max_pages budget ({limit}) was reached", "warn")
    await call.log(f"Fetched {fetched} page(s), {failed} failed")
    return out
