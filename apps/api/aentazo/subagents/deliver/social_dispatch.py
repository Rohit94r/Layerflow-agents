"""social_dispatch: share the social posts of each article to the workspace's social and message channels — after a human
approved it (or with that approval switched off).

1. Channels = setting `social_connections`, else every connection of a social / message kind (LinkedIn, X, Telegram, Slack,
   Discord). Website connections (Next.js, WordPress, Ghost, webhook) are never used: the article is already there.
2. None → a clear note, nothing is sent, the posts stay saved on the article for copy and paste.
3. `call.gate("publish")` pauses the run for approval unless the workspace switched that approval off.
4. publish.connection per article: each channel gets the variant matching its format (LinkedIn post, X thread…); a channel the
   article already went to is skipped by the publisher itself, so a rerun never posts twice.
item.data.publication = {results: [{connection_id, connection, kind, status, url, error}]}."""

from __future__ import annotations

import uuid
from typing import Any

from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem

SOCIAL_KINDS = ("linkedin", "x", "telegram", "slack", "discord")


async def social_connections(tenant_id: uuid.UUID, ids: list[str]) -> list[dict[str, str]]:
    """[{id, name, kind}] of the named connections of this workspace (social kinds only), or of every social connection."""
    from sqlalchemy import select

    from aentazo.core.db import session_factory
    from aentazo.models import Connection

    async with session_factory()() as db:
        rows = list((await db.execute(select(Connection).where(Connection.tenant_id == tenant_id).order_by(Connection.created_at))).scalars())
    rows = [c for c in rows if c.kind in SOCIAL_KINDS]
    if ids:
        wanted = {str(i) for i in ids}
        rows = [c for c in rows if str(c.id) in wanted]
    return [{"id": str(c.id), "name": c.name, "kind": c.kind} for c in rows]


def _clean(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"connection_id": r.get("connection_id"), "connection": r.get("connection_name"), "kind": r.get("kind"), "status": r.get("status"),
             "url": r.get("url"), "error": r.get("error")} for r in results if isinstance(r, dict)]


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    ready = [it for it in items if (it.content_id or it.data.get("content_id")) and it.data.get("posts")]
    if not ready:
        call.notes.append("No social posts to share in this run")
        await call.log("Nothing to share")
        return items
    conns = await social_connections(call.tenant.id, [str(x) for x in call.setting("social_connections", []) or []])
    if not conns:
        note = "No social channel connected (LinkedIn, X, Telegram, Slack or Discord): the posts are saved on each article, ready to copy"
        call.notes.append(note)
        await call.log(note, "warn")
        for it in ready:
            it.data["publication"] = {"results": [], "note": note}
        return items

    names = ", ".join(c["name"] for c in conns)
    if not await call.gate("publish", pending=len(ready), what=f"share {len(ready)} article(s) on {names}"):
        return items

    shared = 0
    for it in ready:
        await call.check_cancel()
        cid = str(it.content_id or it.data.get("content_id"))
        results = await call.tool("publish.connection", summary=lambda r: {"deliveries": len(r)}, content_id=cid,
                                  connection_ids=[c["id"] for c in conns])
        clean = _clean(results or [])
        it.data["publication"] = {"results": clean}
        if any(r["status"] in ("published", "manual") for r in clean):
            shared += 1
        for r in clean:
            if r["status"] == "failed":
                await call.log(f"'{it.title[:60]}' → {r['connection']} failed: {r['error']}", "warn")
    await call.log(f"Shared {shared} of {len(ready)} article(s) on {names}")
    return items
