"""publish_dispatch: deliver approved content to the client's website and channels — after a human approved it.

1. Candidates = items whose content (content.list) is a draft or approved, and that the quality gate did not fail
   (flags quality_failed / duplicate / verify_failed, or data.quality.passed == false are skipped with a log line).
2. Connections = setting `connections`, else every publishing connection of the workspace (Next.js, WordPress,
   webhook, Ghost, Telegram, LinkedIn, X). None → a clear note, nothing is sent, the content stays approved.
3. `call.gate("publish")` pauses the run for approval unless the workspace switched that approval off. After the
   approval, drafts of this run are approved by the reviewer and published; a draft nobody approved never goes out.
4. publish.connection per item (delivery recorded on the content + webhook log); optional IndexNow notification.
item.data.publication = {results: [{connection, kind, status, url, error}], live_url}."""

from __future__ import annotations

import uuid
from typing import Any

from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem
from aentazo.queue.jobs import RetryableError
from aentazo.services.fetcher import FetchError

SKIP_FLAGS = ("quality_failed", "duplicate", "verify_failed")


async def publishing_connections(tenant_id: uuid.UUID, ids: list[str]) -> list[dict[str, str]]:
    """[{id, name, kind}] of the named connections (this workspace only), or of every publishing connection."""
    from sqlalchemy import select

    from aentazo.core.db import session_factory
    from aentazo.models import Connection
    from aentazo.platform.tools import TOOLS

    kinds = set(TOOLS["publish.connection"].requires_connection or [])
    async with session_factory()() as db:
        rows = list((await db.execute(select(Connection).where(Connection.tenant_id == tenant_id).order_by(Connection.created_at))).scalars())
    if ids:
        wanted = [str(i) for i in ids]
        rows = [c for c in rows if str(c.id) in wanted]
    else:
        rows = [c for c in rows if c.kind in kinds]
    return [{"id": str(c.id), "name": c.name, "kind": c.kind} for c in rows]


def _clean(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"connection_id": r.get("connection_id"), "connection": r.get("connection_name"), "kind": r.get("kind"),
             "status": r.get("status"), "url": r.get("url"), "error": r.get("error")} for r in results if isinstance(r, dict)]


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    content = {c["id"]: c for c in await call.tool("content.list", summary=lambda r: {"items": len(r)}, limit=1000)}
    candidates: list[tuple[FlowItem, dict[str, Any]]] = []
    for it in items:
        cid = it.content_id or it.data.get("content_id")
        c = content.get(str(cid)) if cid else None
        if c is None:
            continue
        if c["status"] == "published":
            pubs = [p for p in c.get("publications") or [] if isinstance(p, dict)]
            it.data["publication"] = {"results": _clean(pubs), "live_url": next((p.get("url") for p in pubs if p.get("status") == "published"
                                                                                  and p.get("url")), None)}
            continue
        bad = [f for f in SKIP_FLAGS if f in it.flags]
        if bad or (it.data.get("quality") or {}).get("passed") is False:
            await call.log(f"Not published: '{it.title[:60]}' ({', '.join(bad) or 'quality gate failed'})", "warn")
            call.flag(it, "not_published")
            continue
        if c["status"] not in ("draft", "approved"):
            await call.log(f"Not published: '{it.title[:60]}' is {c['status']}", "warn")
            continue
        candidates.append((it, c))
    if not candidates:
        call.notes.append("Nothing to publish in this run")
        await call.log("Nothing to publish")
        return items

    conns = await publishing_connections(call.tenant.id, [str(x) for x in call.setting("connections", []) or []])
    if not conns:
        note = "No publishing connection configured: content stays approved, not published"
        call.notes.append(note)
        await call.log(note, "warn")
        for it, _c in candidates:
            it.data["publication"] = {"results": [], "live_url": None, "note": note}
        return items

    names = ", ".join(c["name"] for c in conns)
    if not await call.gate("publish", pending=len(candidates), what=f"publish {len(candidates)} item(s) to {names}"):
        return items

    # After approval the reviewer's decision is in the database: re-read the content status.
    content = {c["id"]: c for c in await call.tool("content.list", summary=lambda r: {"items": len(r)}, limit=1000)}
    live_urls: list[str] = []
    published = 0
    for it, c in candidates:
        await call.check_cancel()
        current = content.get(c["id"], c)
        if current["status"] not in ("approved", "published"):
            await call.log(f"'{it.title[:60]}' was not approved ({current['status']}): not published", "warn")
            call.flag(it, "not_published")
            continue
        results = await call.tool("publish.connection", summary=lambda r: {"deliveries": len(r)}, content_id=c["id"],
                                  connection_ids=[x["id"] for x in conns])
        clean = _clean(results or [])
        live = next((r["url"] for r in clean if r["status"] == "published" and r["url"]), None)
        it.data["publication"] = {"results": clean, "live_url": live}
        if live:
            live_urls.append(live)
        if clean and all(r["status"] == "failed" for r in clean):
            call.flag(it, "publish_failed")
        elif any(r["status"] == "published" for r in clean):
            published += 1
    key = str(call.setting("indexnow_key", "") or "").strip()
    if key and live_urls:
        try:
            await call.tool("indexnow.submit", summary=lambda r: r, urls=live_urls, key=key)
        except (FetchError, RetryableError, ValueError) as exc:
            await call.log(f"IndexNow notification failed: {exc}", "warn")
    await call.log(f"Published {published} of {len(candidates)} item(s) to {names}")
    return items
