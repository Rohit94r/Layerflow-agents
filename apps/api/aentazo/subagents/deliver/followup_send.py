"""followup_send: writes and sends the follow-ups that followup_plan found due. The wording is fixed from the sender settings
(aentazo.leads.outreach.followup_steps: a short bump, then a short breakup note) and always ends with the opt-out line; no
model writes it and nothing about the lead is invented. Drafts are always saved in the Outreach messages dataset (kind
followup_bump / followup_breakup). A send happens only with an email connection and after the outreach approval; the message
and the lead are marked sent / failed. Without a connection the drafts stay drafts and a note says so."""

from __future__ import annotations

from typing import Any

from aentazo.core.db import utcnow
from aentazo.harness.context import AgentCall
from aentazo.leads.followup import followup_message_id
from aentazo.leads.outreach import Sender, assemble_email, company_label, connection_of, followup_steps, greeting
from aentazo.platform.flow import FlowItem
from aentazo.queue.jobs import JobError
from aentazo.services.fetcher import FetchError


def compose(d: dict[str, Any], sender: Sender, kind: str) -> tuple[str, str]:
    step = next(s for s in followup_steps(sender, 3) if s["label"] == kind)
    company = company_label(d) or "your company"
    body = step["text"].replace("{{company_name}}", company).replace("{{first_name}}", str(d.get("first_name") or "there"))
    # followup_steps text already holds the sender block and opt-out line; swap its fixed "Hi {{first_name}}," greeting.
    body = body.split("\n\n", 1)[1] if body.startswith("Hi ") else body
    return step["subject"], f"{greeting(d)}\n\n{body}"


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    from aentazo.platform.connections import DeliveryError

    targets = [it for it in items if isinstance(it.data.get("followup_due"), dict) and it.data.get("email")]
    if not targets:
        await call.log("No follow-up is due")
        return items
    sender = Sender.from_settings(call.setting)
    ds = str(call.setting("messages_dataset", "") or "")
    leads_ds = str(call.setting("leads_dataset", "") or "")
    conn = connection_of(call.setting, "email_connection")
    drafts: list[tuple[FlowItem, dict[str, Any]]] = []
    for it in targets:
        d = it.data
        kind = str(d["followup_due"]["kind"])
        subject, body = compose(d, sender, kind)
        rec = {"message_id": followup_message_id(str(d["lead_id"]), kind), "lead_id": d["lead_id"], "kind": f"followup_{kind}",
               "channel": "email", "subject": subject, "body": body, "variant": "template", "status": "draft"}
        drafts.append((it, rec))
    if ds:
        await call.tool("dataset.upsert", summary=lambda c: c, dataset_id=ds, records=[(r, it.data.get("source_url")) for it, r in drafts])
    stats = call.shared.setdefault("outreach_results", {})
    stats["followup"] = {"drafted": len(drafts), "sent": 0, "failed": 0}
    if not conn:
        note = "No email connection configured: follow-ups were saved as drafts and nothing was sent"
        call.notes.append(note)
        await call.log(note, "warn")
        return items
    n = len(drafts)
    if not await call.gate("outreach", pending=n, what=f"send {n} follow-up email(s) to leads"):
        return items
    sent = failed = 0
    msg_rows, lead_rows = [], []
    for it, rec in drafts:
        await call.check_cancel()
        at = utcnow().isoformat()
        try:
            await call.tool("email.send", summary=lambda r: {"ok": bool(r.get("ok"))}, connection_id=conn, to=str(it.data["email"]).strip(),
                            subject=rec["subject"], text=rec["body"], reply_to=sender.email or None)
            rec.update(status="sent", sent_at=at, error="")
            sent += 1
        except (DeliveryError, FetchError, JobError, ValueError) as exc:
            rec.update(status="failed", error=str(exc)[:300])
            call.flag(it, "followup_failed")
            failed += 1
        msg_rows.append(({k: rec.get(k) for k in ("message_id", "status", "sent_at", "error") if rec.get(k)}, it.data.get("source_url")))
        lead_rows.append(({"lead_id": it.data["lead_id"], "followup_status": f"{it.data['followup_due']['kind']}_{rec['status']}"}, it.data.get("source_url")))
    if ds and msg_rows:
        await call.tool("dataset.upsert", summary=lambda c: c, dataset_id=ds, records=msg_rows)
    if leads_ds and lead_rows:
        await call.tool("dataset.upsert", summary=lambda c: c, dataset_id=leads_ds, records=lead_rows)
    stats["followup"].update(sent=sent, failed=failed)
    await call.log(f"{sent} of {n} follow-up(s) sent" + (f", {failed} failed (flagged)" if failed else ""))
    return items
