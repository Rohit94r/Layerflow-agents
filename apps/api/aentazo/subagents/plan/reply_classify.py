"""reply_classify: reads replies from leads (items whose data has `reply_text`, usually from the reply webhook or a mailbox
forwarder) and sorts each one with fixed phrase rules (aentazo.leads.followup): unsubscribe, out of office, not interested,
interested, question or unknown. The lead is found by its email in the Leads dataset; its status becomes do_not_contact
(unsubscribe), lost (not interested) or replied (interested / question), so no later email or follow-up goes to someone who
said no. An out-of-office or unknown reply changes nothing. Every reply is logged in the replies dataset (an excerpt, not the
whole mail). Handled replies leave the flow, so they are never scored as new enquiries; other items pass through."""

from __future__ import annotations

import hashlib

from aentazo.core.db import utcnow
from aentazo.harness.context import AgentCall
from aentazo.leads.followup import STATUS_FOR_REPLY, classify_reply
from aentazo.leads.normalize import normalize_email
from aentazo.platform.flow import FlowItem


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    replies = [it for it in items if it.data.get("reply_text")]
    if not replies:
        return items
    ds = str(call.setting("leads_dataset", "") or "")
    rds = str(call.setting("replies_dataset", "") or "")
    rows = await call.tool("dataset.query", summary=lambda r: {"records": len(r)}, dataset_id=ds, limit=5000) if ds else []
    by_email = {normalize_email(r.get("email")): r for r in rows or [] if r.get("email")}
    lead_rows, reply_rows, counts = [], [], {}
    now = utcnow().isoformat()
    for it in replies:
        d = it.data
        email = normalize_email(d.get("email") or d.get("from"))
        label, phrase = classify_reply(str(d.get("reply_text")))
        lead = by_email.get(email) if email else None
        new_status = STATUS_FOR_REPLY.get(label)
        action = "no lead matched" if lead is None else (f"status set to {new_status}" if new_status else "no change")
        counts[label] = counts.get(label, 0) + 1
        d.update(reply_intent=label, reply_rule=phrase)
        if lead is not None and new_status:
            lead_rows.append(({"lead_id": lead["lead_id"], "status": new_status, "reply_intent": label}, lead.get("source_url")))
        rid = "rp_" + hashlib.sha1(f"{email}|{d.get('reply_text')}".encode()).hexdigest()[:12]
        reply_rows.append(({"reply_id": rid, "lead_id": (lead or {}).get("lead_id"), "email": email, "intent": label, "rule": phrase,
                            "excerpt": " ".join(str(d.get("reply_text")).split())[:300], "action": action, "at": now}, None))
    if ds and lead_rows:
        await call.tool("dataset.upsert", summary=lambda c: c, dataset_id=ds, records=lead_rows)
    if rds and reply_rows:
        await call.tool("dataset.upsert", summary=lambda c: c, dataset_id=rds, records=reply_rows)
    call.shared["reply_results"] = counts
    await call.log("Replies sorted: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    kept = [it for it in items if not it.data.get("reply_text")]
    questions = [it for it in replies if it.data.get("reply_intent") == "question"]
    return kept + questions  # a question stays in the flow so the Knowledge Answerer can draft an answer
