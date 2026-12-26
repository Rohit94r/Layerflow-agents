"""telegram_notify: ONE summary message for the whole outreach run (counts, the top hot leads, the campaign status) to the
Telegram connections chosen in `telegram_connections`, through notify.send, after the notification approval (separate from
the outreach approval). The message is built by code from this run's results: no model. Nothing is sent when the run did
nothing, when no connection is set (a note) or in a test run. Each notification is logged in the Outreach messages dataset."""

from __future__ import annotations

import hashlib
from typing import Any

from aentazo.core.db import utcnow
from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem
from aentazo.queue.jobs import JobError
from aentazo.services.fetcher import FetchError

TOP_HOT = 3


def summary_text(items: list[FlowItem], results: dict[str, Any]) -> str:
    leads = [it.data for it in items if it.data.get("lead_id") or it.data.get("email")]
    lines = [f"Outreach run: {len(leads)} lead(s) reviewed"]
    w, p, c = results.get("welcome"), results.get("proposals"), results.get("campaign")
    if w:
        lines.append(f"Welcome emails: {w.get('drafted', 0)} drafted, {w.get('sent', 0)} sent, {w.get('failed', 0)} failed")
    if p:
        lines.append(f"Proposals: {p.get('drafted', 0)} drafted, {p.get('created', 0)} created, {p.get('failed', 0)} failed")
    if c:
        lines.append(f"Campaign '{c.get('name')}': {c.get('status')} ({c.get('leads', 0)} lead(s), {c.get('variants', 0)} variant(s))")
    hot = sorted((d for d in leads if d.get("category") == "hot"), key=lambda d: (-int(d.get("score") or 0), str(d.get("lead_id"))))[:TOP_HOT]
    if hot:
        lines.append("Top hot leads:")
        lines += [f"- {d.get('company_short') or d.get('company') or d.get('name') or d.get('email')} ({d.get('score')}/100)" for d in hot]
    return "\n".join(lines)[:3500]


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    from aentazo.platform.connections import DeliveryError

    results = call.shared.get("outreach_results") or {}
    if not results:
        await call.log("Nothing was drafted or sent in this run: no notification")
        return items
    conns = [str(c) for c in call.setting("telegram_connections", []) or [] if c]
    if not conns:
        note = "No Telegram connection configured: nobody was notified"
        call.notes.append(note)
        await call.log(note, "warn")
        return items
    text = summary_text(items, results)
    if not await call.gate("notify", pending=len(conns), what=f"send the outreach summary to {len(conns)} Telegram chat(s)"):
        return items
    ds = str(call.setting("messages_dataset", "") or "")
    rows, ok = [], 0
    for cid in conns:
        await call.check_cancel()
        at = utcnow().isoformat()
        rec = {"message_id": "msg_" + hashlib.sha1(f"notify|{cid}|{at}".encode()).hexdigest()[:12], "lead_id": "", "kind": "notification",
               "channel": "telegram", "subject": "Outreach summary", "body": text}
        try:
            await call.tool("notify.send", summary=lambda r: {"ok": bool(r)}, connection_id=cid, text=text, subject="Outreach summary")
            rec.update(status="sent", sent_at=at)
            ok += 1
        except (DeliveryError, FetchError, JobError, ValueError) as exc:
            rec.update(status="failed", error=str(exc)[:300])
            await call.log(f"Telegram notification failed: {str(exc)[:200]}", "warn")
        rows.append((rec, None))
    if ds and rows:
        await call.tool("dataset.upsert", summary=lambda c: c, dataset_id=ds, records=rows)
    call.shared["telegram_notified"] = ok
    await call.log(f"{ok} of {len(conns)} Telegram notification(s) sent")
    return items
