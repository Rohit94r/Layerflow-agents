"""The Leads dataset as a work queue, so the room runs by itself every few hours without anybody passing items around.

Finder agents (web, maps, intent) save each new lead with status `new`. The enricher and the scorer pull every `new` lead
that the current run did not hand them, so one finder that ran as a side step never loses its leads. The scorer then sets
`open` (scored) or `no_contact` (no email and no phone after enrichment), so a lead is never worked on twice.

    pull_new(call, items)   -> items + the `new` rows of the Leads dataset (capped by `queue_limit`)
    is_inbound(items)       -> True when an item is an enquiry or reply from a person: the queue is then left alone"""

from __future__ import annotations

from typing import Any

from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem

QUEUE_STATUS = "new"


def item_from_row(row: dict[str, Any]) -> FlowItem:
    data = {k: v for k, v in row.items() if k not in ("key", "id") and v not in (None, "")}
    return FlowItem(title=str(row.get("name") or row.get("company") or row.get("email") or row.get("phone") or "Lead"),
                    url=row.get("source_url") or None, data=data)


def is_inbound(items: list[FlowItem]) -> bool:
    return any(str(it.data.get("source_type") or "") == "webhook" or it.data.get("consent_basis") == "inbound_enquiry"
               or it.data.get("reply_text") for it in items)


async def pull_new(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    if not call.setting("pull_queue", True) or is_inbound(items):
        return items
    ds = str(call.setting("leads_dataset", "") or "")
    if not ds:
        return items
    have = {str(it.data.get("lead_id")) for it in items if it.data.get("lead_id")}
    limit = max(1, int(call.setting("queue_limit", 100) or 100))
    rows = await call.tool("dataset.query", summary=lambda r: {"records": len(r)}, dataset_id=ds, limit=5000)
    fresh = [r for r in rows or [] if str(r.get("status") or "") == QUEUE_STATUS and r.get("lead_id") and str(r["lead_id"]) not in have]
    fresh = sorted(fresh, key=lambda r: str(r.get("lead_id")))[:limit]
    if fresh:
        await call.log(f"{len(fresh)} lead(s) waiting from earlier finders added to this run")
    return [*items, *(item_from_row(r) for r in fresh)]
