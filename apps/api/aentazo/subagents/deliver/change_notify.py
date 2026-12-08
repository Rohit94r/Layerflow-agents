"""change_notify: tell people about changed pages (Slack, Telegram, Discord, email or a webhook), after approval unless the
workspace switched that approval off. Settings: notify_connections, notify_max (default 10 messages per run).

One short message per changed page: what changed, the old and new values and the link. When more pages changed than
`notify_max`, the rest are summarised in one last message; every change stays in the changes dataset. First-run baselines are not
changes and are never announced. item.data.notified = [{connection_id, ok, error}] on the pages that were announced."""

from __future__ import annotations

from typing import Any

from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem
from aentazo.queue.jobs import RetryableError
from aentazo.services.fetcher import FetchError


def message(it: FlowItem) -> str:
    c: dict[str, Any] = it.data.get("change") or {}
    lines = [f"Page changed: {it.title[:100]}", str(c.get("summary") or "The page changed")]
    if c.get("old_value") or c.get("new_value"):
        lines.append(f"Before: {str(c.get('old_value') or '-')[:160]}\nNow: {str(c.get('new_value') or '-')[:160]}")
    lines.append(it.url or "")
    return "\n".join(x for x in lines if x)[:1500]


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    from aentazo.platform.connections import DeliveryError

    conns = [str(c) for c in call.setting("notify_connections", []) or [] if c]
    targets = [it for it in items if it.data.get("changed")]
    if not targets:
        await call.log("No page changed: nobody to notify")
        return items
    if not conns:
        note = "No notification connection configured: nobody was notified"
        call.notes.append(note)
        await call.log(note, "warn")
        return items
    limit = max(1, int(call.setting("notify_max", 10)))
    if not await call.gate("notify", pending=len(targets), what=f"notify about {len(targets)} changed page(s)"):
        return items
    sent = 0
    for it in targets[:limit]:
        await call.check_cancel()
        results = []
        for cid in conns:
            try:
                await call.tool("notify.send", summary=lambda r: {"ok": bool(r)}, connection_id=cid, text=message(it),
                                subject=f"Page changed: {it.title[:80]}")
                results.append({"connection_id": cid, "ok": True, "error": None})
                sent += 1
            except (DeliveryError, FetchError, RetryableError, ValueError) as exc:
                results.append({"connection_id": cid, "ok": False, "error": str(exc)[:200]})
                call.flag(it, "notify_failed")
        it.data["notified"] = results
    rest = targets[limit:]
    if rest:
        text = f"{len(rest)} more page(s) changed. Open the changes table to see them:\n" + "\n".join(f"- {i.url}" for i in rest[:15])
        for cid in conns:
            try:
                await call.tool("notify.send", summary=lambda r: {"ok": bool(r)}, connection_id=cid, text=text[:1500], subject="More page changes")
            except (DeliveryError, FetchError, RetryableError, ValueError) as exc:
                await call.log(f"Summary message to {cid} failed: {str(exc)[:120]}", "warn")
    await call.log(f"{sent} notification(s) sent for {len(targets)} changed page(s)")
    return items
