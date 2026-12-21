"""Lead Scorer & Router (lead_scorer), the lead's own step, followed by reason_write → crm_push → team_notify.

Input: leads from the Lead Finder, or enquiries from the Lead Desk webhook (a form post becomes one item whose data
holds the form fields: name, email, phone, city, course, budget, timeline / timeline_days, source, message).

Deterministic: aentazo.leads.scoring gives the score, category, breakdown and owner (city → owner map). A lead with
the same email or phone as another OPEN lead from an earlier enquiry is a duplicate (−30); re-running the same
enquiry (same submitted fields) is recognised and scores the same. Every lead is upserted into the Leads dataset."""

from __future__ import annotations

from typing import Any

from aentazo.harness.context import AgentCall
from aentazo.leads.normalize import lead_id, normalize_email, normalize_lead, normalize_phone
from aentazo.leads.queue import pull_new
from aentazo.leads.scoring import ScoreConfig, score_lead, submission_id
from aentazo.core.db import utcnow
from aentazo.platform.flow import FlowItem

# Enrichment / evidence fields (from the Lead Finder and Lead Enricher) carried through to the item and the Leads dataset.
CARRY_KEYS = ("first_name", "company_short", "industry", "company_size", "linkedin_url", "maps_url", "email_status", "phone_normalized",
              "missing_fields", "enrichment_attempts", "evidence", "source_type", "consent_basis", "email_flags", "intent", "intent_signal",
              "rating", "reviews", "icebreaker", "email_risk", "talking_points")
FORM_KEYS = (*CARRY_KEYS, "name", "company", "email", "phone", "city", "course", "budget", "timeline_days", "timeline", "source", "message", "website",
             "source_url", "captured_at", "lead_id")
DATASET_KEYS = ("lead_id", "name", "company", "email", "phone", "city", "course", "budget", "timeline_days", "source", "source_url",
                "captured_at", "score", "category", "owner", "score_breakdown", "status",
                "first_name", "company_short", "website", "industry", "company_size", "linkedin_url", "maps_url", "email_status",
                "phone_normalized", "missing_fields", "enrichment_attempts", "evidence", "source_type", "consent_basis", "intent", "rating", "reviews",
                "icebreaker", "email_risk")


def lead_from_item(it: FlowItem) -> dict[str, Any]:
    d = it.data or {}
    lead = {k: d.get(k) for k in FORM_KEYS if d.get(k) not in (None, "", [])}
    if not lead.get("name") and it.title and it.title not in ("Webhook submission", "API input", "Input"):
        lead["name"] = it.title
    if not lead.get("message") and it.text and it.text.strip()[:1] != "{":
        lead["message"] = it.text[:2000]
    lead.setdefault("source_url", it.url)
    return lead


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    items = [it for it in items if not it.data.get("reply_text")]  # a reply is handled by the Follow-up Desk, never scored as an enquiry
    items = await pull_new(call, items)
    cfg = ScoreConfig.from_settings(call.setting)
    ds = str(call.setting("leads_dataset", "") or "")
    existing: list[dict[str, Any]] = []
    if ds:
        existing = await call.tool("dataset.query", summary=lambda r: {"records": len(r)}, dataset_id=ds, limit=5000)
    out: list[FlowItem] = []
    rows = []
    no_contact: list = []
    skipped = 0
    for it in items:
        raw = lead_from_item(it)
        lead = normalize_lead(raw)
        lead["course"] = raw.get("course")
        lead["budget"] = raw.get("budget")
        lead["timeline"] = raw.get("timeline")
        lead["timeline_days"] = raw.get("timeline_days")
        lead["source"] = raw.get("source") or ("webhook" if it.data.get("message") or it.data.get("email") else "lead_finder")
        lead["message"] = raw.get("message")
        if not (lead.get("email") or lead.get("phone")):
            skipped += 1
            if raw.get("lead_id") and ds:  # close it, so a later run does not pick it up again
                no_contact.append(({"lead_id": raw["lead_id"], "status": "no_contact"}, raw.get("source_url")))
            await call.log(f"Not a lead (no valid email or phone): '{it.title[:60]}'", "warn")
            continue
        if not raw.get("source_type"):
            # an enquiry from the Lead Desk form or webhook (the finder sets source_type; its source is public_page)
            inbound = lead["source"] not in ("lead_finder", "public_page")
            lead["source_type"] = "webhook" if inbound else "website"
        if not raw.get("consent_basis"):
            lead["consent_basis"] = "inbound_enquiry" if lead["source_type"] in ("webhook", "manual") else "public_business_contact"
        lid = raw.get("lead_id") or lead_id(lead)
        sub = submission_id(lead)
        duplicate = False
        for r in existing:
            if str(r.get("status") or "") != "open":
                continue
            same_contact = (lead.get("email") and normalize_email(r.get("email")) == lead["email"]) or (
                lead.get("phone") and normalize_phone(r.get("phone")) == lead["phone"])
            if not same_contact:
                continue
            if r.get("lead_id") == lid and r.get("submission_id") == sub:
                continue  # the same enquiry scored again (re-run): not a duplicate
            duplicate = True
            break
        result = score_lead(lead, cfg, duplicate_open=duplicate)
        data = {**lead, "lead_id": lid, "submission_id": sub, "score": result["score"], "category": result["category"],
                "score_breakdown": result["score_breakdown"], "owner": result["owner"], "status": "open", "duplicate_of_open": duplicate,
                "captured_at": raw.get("captured_at") or utcnow().isoformat(), "signals": result["signals"],
                "budget": result["signals"]["budget"], "budget_text": raw.get("budget"),
                "timeline_days": result["signals"]["timeline_days"]}
        out.append(FlowItem(id=it.id, title=data.get("name") or data.get("email") or data.get("phone") or "Lead", url=data.get("source_url"),
                            text=it.text, data=data, flags=list(it.flags)))
        rows.append(({**{k: data.get(k) for k in DATASET_KEYS}, "submission_id": sub}, data.get("source_url")))
    if ds and (rows or no_contact):
        await call.tool("dataset.upsert", summary=lambda c: c, dataset_id=ds, records=[*rows, *no_contact])
    hot = sum(1 for it in out if it.data["category"] == "hot")
    warm = sum(1 for it in out if it.data["category"] == "warm")
    call.shared["report_facts"] = {"leads_scored": len(out), "hot": hot, "warm": warm, "cold": len(out) - hot - warm, "not_leads": skipped}
    await call.log(f"Scored {len(out)} lead(s): {hot} hot, {warm} warm, {len(out) - hot - warm} cold"
                   + (f"; {skipped} item(s) were not leads" if skipped else ""))
    return out
