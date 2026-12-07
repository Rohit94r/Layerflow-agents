"""crm_push: send qualifying leads to the client's CRM through an allowlisted REST API connection — after approval.

Settings: crm_connection (REST API connection; the first one is used), crm_path (default /leads), crm_min_category
(hot | warm | cold, default warm), leads_dataset. Only lead fields are sent (never internal data). Every attempt is
recorded on the lead (data.crm = {status, http_status, response_id, at, error}) and in the connection's delivery log;
the Leads dataset row gets crm_status. No connection → a clear note, the leads stay in the dataset."""

from __future__ import annotations

from typing import Any

from aentazo.harness.context import AgentCall
from aentazo.leads.scoring import CATEGORY_RANK
from aentazo.core.db import utcnow
from aentazo.platform.flow import FlowItem
from aentazo.queue.jobs import RetryableError
from aentazo.services.fetcher import FetchError

SENT_FIELDS = ("lead_id", "name", "company", "email", "phone", "city", "course", "budget", "timeline_days", "source", "source_url",
               "score", "category", "owner", "reason", "captured_at")


def crm_body(data: dict[str, Any]) -> dict[str, Any]:
    return {k: data.get(k) for k in SENT_FIELDS if data.get(k) not in (None, "", [])}


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    from aentazo.platform.connections import DeliveryError

    conns = [str(c) for c in call.setting("crm_connection", []) or [] if c]
    min_rank = CATEGORY_RANK.get(str(call.setting("crm_min_category", "warm")), 2)
    qualifying = [it for it in items if CATEGORY_RANK.get(str(it.data.get("category")), 0) >= min_rank and it.data.get("crm_status") != "sent"]
    if not qualifying:
        await call.log("No lead qualifies for the CRM in this run")
        return items
    if not conns:
        note = "No CRM connection configured: leads stay in the Leads dataset"
        call.notes.append(note)
        await call.log(note, "warn")
        for it in qualifying:
            it.data["crm_status"] = "not_configured"
        return items
    n = len(qualifying)
    if not await call.gate("crm_push", pending=n, what=f"send {n} lead(s) to the CRM"):
        return items
    path = str(call.setting("crm_path", "/leads") or "/leads")
    sent = 0
    rows = []
    for it in qualifying:
        await call.check_cancel()
        at = utcnow().isoformat()
        try:
            res = await call.tool("http.request", summary=lambda r: {"status": r.get("status")}, connection_id=conns[0], method="POST",
                                  path=path, body=crm_body(it.data))
        except (DeliveryError, FetchError, RetryableError, ValueError) as exc:
            it.data["crm"] = {"status": "failed", "http_status": None, "response_id": None, "at": at, "error": str(exc)[:300]}
            it.data["crm_status"] = "failed"
            call.flag(it, "crm_failed")
        else:
            body = res.get("body") if isinstance(res, dict) else None
            rid = body.get("id") if isinstance(body, dict) else None
            it.data["crm"] = {"status": "sent", "http_status": res.get("status") if isinstance(res, dict) else None,
                              "response_id": str(rid) if rid is not None else None, "at": at, "error": None}
            it.data["crm_status"] = "sent"
            sent += 1
        if it.data.get("lead_id"):
            rows.append(({"lead_id": it.data["lead_id"], "crm_status": it.data["crm_status"]}, it.data.get("source_url")))
    ds = str(call.setting("leads_dataset", "") or "")
    if ds and rows:
        await call.tool("dataset.upsert", summary=lambda c: c, dataset_id=ds, records=rows)
    await call.log(f"{sent} of {n} lead(s) sent to the CRM")
    return items
