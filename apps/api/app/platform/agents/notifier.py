"""notifier: send a message per item, or one digest for all items, to Telegram, Slack, Discord, email (SMTP) or a
webhook. Templates use the same {{placeholders}} as custom AI steps. With no connection picked, the digest goes to the
workspace's in-app notifications (the bell), so room reports work before any channel is connected."""

from __future__ import annotations

from typing import Any

from app.platform.agents.custom_llm import render_template
from app.platform.flow import FlowItem
from app.platform.tools import invoke


def digest(items: list[FlowItem], template: str, title: str) -> str:
    lines = [title, ""] if title else []
    for i, it in enumerate(items, 1):
        lines.append(f"{i}. " + render_template(template, it).strip().replace("\n", " — "))
    return "\n".join(lines).strip()


async def run(ctx, cfg: dict[str, Any], items: list[FlowItem]) -> list[FlowItem]:
    conn_ids = cfg.get("connections") or []
    if not items and cfg.get("skip_when_empty", True):
        await ctx.log("Nothing to send")
        return items
    template = cfg.get("template") or "{{title}}\n{{url}}"
    subject = cfg.get("title") or f"{ctx.workspace_name}: update"
    if not conn_ids:
        if ctx.persist:
            from app.platform.events import notify

            await notify(ctx.tenant.id, "report", subject[:200], digest(items, template, "")[:2000],
                         f"/runs/{ctx.run_id}" if getattr(ctx, "run_id", None) else None, dedupe=False)
        await ctx.log("No channel connected: sent to in-app notifications" + (" (dry run)" if not ctx.persist else ""))
        return items
    if cfg.get("mode") == "per_item":
        messages = [(render_template(template, it), it.title) for it in items]
    else:
        messages = [(digest(items, template, subject), subject)]
    sent = 0
    for conn_id in conn_ids:
        for text, subj in messages:
            await invoke(ctx, "notify.send", summary=lambda r: {"ok": r.get("ok", False)}, connection_id=conn_id, text=text, subject=subj)
            sent += 1
    await ctx.log(f"Sent {sent} message(s) to {len(conn_ids)} connection(s)" + (" (dry run)" if not ctx.persist else ""))
    return items
