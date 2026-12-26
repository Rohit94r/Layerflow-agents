"""welcome_email_build: one email per eligible lead. The writer model writes only the body paragraph(s) from the lead's own
known fields and the sender settings; the code adds the greeting (the first name only when it is known, otherwise
"Hello,"), the call to action, the signature and an opt-out line. Model text with an invented number, address or claim is
rejected and the deterministic template is used instead (source "template"). A grounded answer from the Knowledge Answerer
(item.data.rag_answer) may be included, citing nothing new.

Drafts are ALWAYS saved in the Outreach messages dataset (status draft). A send happens only when an email connection is
configured, only after the outreach approval, and records sent / failed on the message and on the lead. In
`outreach_mode: welcome` this is the only outreach step that acts."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from aentazo.core.db import utcnow
from aentazo.harness.budgets import BudgetExceeded
from aentazo.harness.context import AgentCall
from aentazo.leads.outreach import (Sender, assemble_email, clip, connection_of, eligible_for, facts_text, message_id,
                                    company_label, template_email, validate_email_text)
from aentazo.platform.flow import FlowItem
from aentazo.queue.jobs import JobError
from aentazo.services.fetcher import FetchError


class EmailOut(BaseModel):
    subject: str = Field(min_length=3, max_length=120)
    body: str = Field(min_length=10, max_length=1500)


async def existing_messages(call: AgentCall, ds: str) -> dict[str, dict[str, Any]]:
    if not ds:
        return {}
    rows = await call.tool("dataset.query", summary=lambda r: {"records": len(r)}, dataset_id=ds, limit=5000)
    return {str(r.get("message_id")): r for r in rows or [] if r.get("message_id")}


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    from aentazo.platform.connections import DeliveryError

    sender = Sender.from_settings(call.setting)
    targets = [it for it in items if eligible_for(call.setting, it.data)]
    if not targets:
        await call.log("No lead is eligible for a welcome email")
        return items
    ds = str(call.setting("messages_dataset", "") or "")
    leads_ds = str(call.setting("leads_dataset", "") or "")
    conn = connection_of(call.setting, "email_connection")
    existing = await existing_messages(call, ds)
    system = await call.system_prompt()
    drafts: list[tuple[FlowItem, dict[str, Any]]] = []
    model_used = template_used = reused = already = 0
    for it in targets:
        await call.check_cancel()
        d = it.data
        lid = str(d.get("lead_id") or d.get("email"))
        mid = message_id(lid, "welcome")
        prev = existing.get(mid)
        if prev and prev.get("status") == "sent":
            already += 1
            d["welcome_email"] = {"message_id": mid, "status": "sent", "source": prev.get("variant") or "earlier run"}
            continue
        if prev and prev.get("status") == "draft" and prev.get("body") and prev.get("subject"):
            # The draft the human saw while the run waited for approval is the one that is sent.
            subject, body, source = str(prev["subject"]), str(prev["body"]), str(prev.get("variant") or "template")
            reused += 1
        else:
            subject, body, source = await compose(call, system, d, sender)
            model_used += source == "model"
            template_used += source == "template"
        rec = {"message_id": mid, "lead_id": lid, "kind": "welcome", "channel": "email", "subject": subject, "body": body,
               "variant": source, "status": "draft"}
        d["welcome_email"] = {"message_id": mid, "status": "draft", "source": source, "subject": subject}
        drafts.append((it, rec))
    if ds and drafts:
        await call.tool("dataset.upsert", summary=lambda c: c, dataset_id=ds,
                        records=[({k: v for k, v in rec.items()}, it.data.get("source_url")) for it, rec in drafts])
    await call.log(f"{len(drafts)} welcome email draft(s) saved ({model_used} written by the model, {template_used} from the template, "
                   f"{reused} reused from the earlier draft){f'; {already} already sent' if already else ''}")
    stats = call.shared.setdefault("outreach_results", {})
    stats["welcome"] = {"drafted": len(drafts), "sent": 0, "failed": 0}
    if not drafts:
        return items
    if not conn:
        note = "No email connection configured: welcome emails were saved as drafts and nothing was sent"
        call.notes.append(note)
        await call.log(note, "warn")
        return items
    n = len(drafts)
    if not await call.gate("outreach", pending=n, what=f"send {n} welcome email(s) to leads"):
        return items
    sent = failed = 0
    msg_rows, lead_rows = [], []
    for it, rec in drafts:
        await call.check_cancel()
        d = it.data
        at = utcnow().isoformat()
        try:
            await call.tool("email.send", summary=lambda r: {"ok": bool(r.get("ok"))}, connection_id=conn, to=str(d["email"]).strip(),
                            subject=rec["subject"], text=rec["body"], reply_to=sender.email or None)
            rec.update(status="sent", sent_at=at, error="")
            sent += 1
        except (DeliveryError, FetchError, JobError, ValueError) as exc:
            rec.update(status="failed", error=str(exc)[:300])
            call.flag(it, "welcome_email_failed")
            failed += 1
        d["welcome_email"]["status"] = rec["status"]
        d["outreach_status"] = rec["status"]
        msg_rows.append(({k: rec.get(k) for k in ("message_id", "status", "sent_at", "error") if rec.get(k)}, d.get("source_url")))
        if d.get("lead_id"):
            lead_rows.append(({"lead_id": d["lead_id"], "outreach_status": rec["status"]}, d.get("source_url")))
    if ds and msg_rows:
        await call.tool("dataset.upsert", summary=lambda c: c, dataset_id=ds, records=msg_rows)
    if leads_ds and lead_rows:
        await call.tool("dataset.upsert", summary=lambda c: c, dataset_id=leads_ds, records=lead_rows)
    stats["welcome"].update(sent=sent, failed=failed)
    await call.log(f"{sent} of {n} welcome email(s) sent" + (f", {failed} failed (flagged)" if failed else ""))
    return items


async def compose(call: AgentCall, system: str, d: dict[str, Any], sender: Sender) -> tuple[str, str, str]:
    """(subject, full text, source: model | template)."""
    rag = d.get("rag_answer") or {}
    rag_text = str(rag.get("answer") or "").strip() if isinstance(rag, dict) else ""
    facts = facts_text(d, sender, rag_text)

    def check(out: EmailOut) -> list[str]:
        return validate_email_text(out.subject.strip(), out.body.strip(), facts)

    known = {k: d.get(k) for k in ("first_name", "company", "company_short", "website", "city", "course", "industry", "message",
                                   "consent_basis", "icebreaker") if d.get(k) not in (None, "", [])}
    prompt = ("Write a short first email to this lead. Use ONLY these facts.\n"
              f"Lead facts: {known}\nSender: {sender.name or 'the team'} at {sender.company or 'the company'}\n"
              f"Offer: {sender.offer or '(none given: do not describe an offer)'}\nTone: {sender.tone}\n"
              + (f"Include this grounded answer to their question, without adding anything to it: {rag_text}\n" if rag_text else "")
              + "Write only the subject and the body paragraph(s): no greeting, no sign-off, no unsubscribe line, no numbers, "
                "links or claims that are not in the facts above.")
    try:
        out = await call.model(task="leadgen_welcome_email", prompt=prompt, schema=EmailOut, system=system, role="writer",
                               temperature=0.3, validate=check,
                               context={"lead": known, "sender": {"name": sender.name, "company": sender.company, "offer": sender.offer,
                                                                   "tone": sender.tone}, "rag_answer": rag_text})
        subject, body, source = out.subject.strip(), out.body.strip(), "model"
    except BudgetExceeded:
        raise
    except (JobError, ValueError) as exc:
        subject, body = template_email(d, sender, rag_text)
        source = "template"
        await call.log(f"Template email used for {company_label(d) or d.get('email')}: {str(exc)[:160]}", "warn")
    return clip(subject, 70), assemble_email(d, body, sender), source
