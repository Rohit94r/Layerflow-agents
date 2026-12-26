"""proposal_build: a proposal record for every eligible lead in `proposal_categories` (default hot), built from fixed tokens
(Client.Company, Client.FirstName, Sender.Name, Offer): no model, nothing invented (a token without a value is left out, a
lead without a company name gets no proposal).

Every proposal is ALWAYS saved in the Proposals dataset (status draft). With a proposal connection (PandaDoc) and a template id
it is created as a document, never sent to the client from here (send=false), only after the outreach approval; the row then
becomes created / failed with the document link. A proposal already created for a lead is never created twice."""

from __future__ import annotations

import hashlib
from typing import Any

from aentazo.core.db import utcnow
from aentazo.harness.context import AgentCall
from aentazo.leads.outreach import Sender, categories_from, connection_of, eligibility, first_name, proposal_tokens
from aentazo.platform.flow import FlowItem
from aentazo.queue.jobs import JobError
from aentazo.services.fetcher import FetchError


def proposal_id(lead_id: str) -> str:
    return "prp_" + hashlib.sha1(lead_id.encode()).hexdigest()[:12]


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    from aentazo.platform.connections import DeliveryError

    if str(call.setting("outreach_mode", "full")) == "welcome":
        await call.log("Welcome mode: proposals are not built in this run")
        return items
    cats = categories_from(call.setting, "proposal_categories", ("hot",))
    sender = Sender.from_settings(call.setting)
    ds = str(call.setting("proposals_dataset", "") or "")
    existing: dict[str, dict[str, Any]] = {}
    if ds:
        rows = await call.tool("dataset.query", summary=lambda r: {"records": len(r)}, dataset_id=ds, limit=5000)
        existing = {str(r.get("proposal_id")): r for r in rows or []}
    drafts: list[tuple[FlowItem, dict[str, Any], dict[str, str]]] = []
    skipped_company = 0
    for it in items:
        d = it.data
        if str(d.get("category") or "") not in cats:
            continue
        if d.get("outreach_eligible") is False:
            continue  # the Outreach Composer left this lead out (not open, bad email, over the cap, ...)
        # A lead welcomed earlier in this run is still eligible (the flag was set before any email went out).
        if eligibility({**d, "outreach_status": "", "consent_basis": ""}, cats) is not None:
            continue
        lid = str(d.get("lead_id") or d.get("email"))
        pid = proposal_id(lid)
        if existing.get(pid, {}).get("status") in ("created", "sent"):
            continue
        tokens = proposal_tokens(d, sender)
        if not tokens.get("Client.Company"):
            skipped_company += 1
            continue
        title = f"Proposal for {tokens['Client.Company']}"
        drafts.append((it, {"proposal_id": pid, "lead_id": lid, "company": tokens["Client.Company"], "title": title, "status": "draft"},
                       tokens))
        d["proposal"] = {"proposal_id": pid, "status": "draft"}
    if skipped_company:
        await call.log(f"{skipped_company} lead(s) without a company name got no proposal (the name is never guessed)", "warn")
    if not drafts:
        await call.log("No lead needs a proposal in this run")
        return items
    if ds:
        await call.tool("dataset.upsert", summary=lambda c: c, dataset_id=ds,
                        records=[({**rec, "created_at": utcnow().isoformat()}, it.data.get("source_url")) for it, rec, _ in drafts])
    stats = call.shared.setdefault("outreach_results", {})
    stats["proposals"] = {"drafted": len(drafts), "created": 0, "failed": 0}
    await call.log(f"{len(drafts)} proposal draft(s) saved")
    conn = connection_of(call.setting, "proposal_connection")
    template = str(call.setting("proposal_template_id", "") or "").strip()
    if not conn or not template:
        note = ("No proposal connection configured" if not conn else "No proposal template id set") + ": proposals were saved as drafts and nothing was created"
        call.notes.append(note)
        await call.log(note, "warn")
        return items
    n = len(drafts)
    if not await call.gate("outreach", pending=n, what=f"create {n} proposal(s) in the proposal tool"):
        return items
    created = failed = 0
    rows = []
    for it, rec, tokens in drafts:
        await call.check_cancel()
        d = it.data
        try:
            res = await call.tool("proposal.create", summary=lambda r: {"status": r.get("status")}, connection_id=conn, name=rec["title"],
                                  template_id=template, recipient={"email": str(d["email"]).strip(), "first_name": first_name(d),
                                                                   "last_name": "", "company": rec["company"]},
                                  tokens=tokens, send=False)
            rec.update(status="created", external_id=str(res.get("document_id") or ""), document_url=res.get("url") or "")
            created += 1
        except (DeliveryError, FetchError, JobError, ValueError) as exc:
            rec.update(status="failed")
            call.flag(it, "proposal_failed")
            await call.log(f"Proposal failed for {rec['company']}: {str(exc)[:200]}", "warn")
            failed += 1
        d["proposal"] = {"proposal_id": rec["proposal_id"], "status": rec["status"], "document_url": rec.get("document_url")}
        rows.append(({k: rec.get(k) for k in ("proposal_id", "status", "external_id", "document_url") if rec.get(k)}, d.get("source_url")))
    if ds and rows:
        await call.tool("dataset.upsert", summary=lambda c: c, dataset_id=ds, records=rows)
    stats["proposals"].update(created=created, failed=failed)
    await call.log(f"{created} of {n} proposal(s) created" + (f", {failed} failed (flagged)" if failed else ""))
    return items
