"""team_notify: tell the right people about new leads (Slack, Telegram, Discord, email or a webhook) — after approval
unless the workspace switched that approval off. Settings: notify_connections, notify_categories (default hot).
One short message per lead: who, category and score, owner, the reason and where the lead came from.
item.data.notified = [{connection_id, ok, error}]."""

from __future__ import annotations

from typing import Any

from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem
from aentazo.queue.jobs import RetryableError
from aentazo.services.fetcher import FetchError


def message(d: dict[str, Any]) -> str:
    who = d.get("name") or d.get("company") or d.get("email") or d.get("phone") or "New lead"
    lines = [f"{str(d.get('category', '')).upper()} lead ({d.get('score')}/100): {who}"]
    if d.get("course") or d.get("city"):
        lines.append(" · ".join(str(x) for x in (d.get("course"), d.get("city")) if x))
    if d.get("owner"):
        lines.append(f"Owner: {d['owner']}")
    if d.get("reason"):
        lines.append(str(d["reason"]))
    if d.get("source_url"):
        lines.append(f"Source: {d['source_url']}")
    return "\n".join(lines)[:1500]


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    from aentazo.platform.connections import DeliveryError

    conns = [str(c) for c in call.setting("notify_connections", []) or [] if c]
    cats = set(call.setting("notify_categories", ["hot"]) or ["hot"])
    targets = [it for it in items if it.data.get("category") in cats]
    if not targets:
        await call.log(f"No {'/'.join(sorted(cats))} lead to announce")
        return items
    if not conns:
        note = "No notification connection configured: nobody was notified"
        call.notes.append(note)
        await call.log(note, "warn")
        return items
    if not await call.gate("notify", pending=len(targets), what=f"notify the team about {len(targets)} lead(s)"):
        return items
    ok_count = 0
    for it in targets:
        await call.check_cancel()
        text = message(it.data)
        results = []
        for cid in conns:
            try:
                await call.tool("notify.send", summary=lambda r: {"ok": bool(r)}, connection_id=cid, text=text,
                                subject=f"{str(it.data.get('category', '')).capitalize()} lead: {it.title[:80]}")
                results.append({"connection_id": cid, "ok": True, "error": None})
                ok_count += 1
            except (DeliveryError, FetchError, RetryableError, ValueError) as exc:
                results.append({"connection_id": cid, "ok": False, "error": str(exc)[:200]})
                call.flag(it, "notify_failed")
        it.data["notified"] = results
    await call.log(f"{ok_count} notification(s) sent for {len(targets)} lead(s)")
    return items
