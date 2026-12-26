"""campaign_build: an A/B outreach campaign for the eligible leads. `ab_variants` subject/body variants (step 1, sent with no
delay) use the Instantly lead variables {{first_name}} / {{company_name}}; the writer model writes them from the sender
settings only (validated: no invented numbers, addresses or claims, only those two placeholders), otherwise the deterministic
template variants are used. `campaign_steps` (default 1) optionally adds fixed-wording follow-ups: a bump after 3 days and a
breakup after 4 more. Bodies are HTML <p> blocks (Instantly drops text outside tags) and every body ends with a plain-text
opt-out line.

The campaign is ALWAYS recorded in the Outreach campaigns dataset (status draft). With an Instantly connection it is created
(paused unless `activate_campaign`) only after the outreach approval, then marked created / active / failed (a lead's
"sent" status from a welcome email is kept). In `outreach_mode: welcome` this step only logs a note."""

from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel, Field

from aentazo.core.db import utcnow
from aentazo.harness.budgets import BudgetExceeded
from aentazo.harness.context import AgentCall
from aentazo.leads.outreach import (Sender, campaign_body, campaign_id_for, campaign_lead, campaign_variants_template, clip,
                                    connection_of, eligible_for, followup_steps, html_body, validate_variant_text)
from aentazo.platform.flow import FlowItem
from aentazo.queue.jobs import JobError
from aentazo.services.fetcher import FetchError


class VariantOut(BaseModel):
    subject: str = Field(min_length=3, max_length=120)
    body: str = Field(min_length=10, max_length=1500)


class VariantsOut(BaseModel):
    variants: list[VariantOut] = Field(min_length=1, max_length=3)


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    from aentazo.platform.connections import DeliveryError

    if str(call.setting("outreach_mode", "full")) == "welcome":
        await call.log("Welcome mode: campaigns are not built in this run")
        return items
    sender = Sender.from_settings(call.setting)
    targets = [it for it in items if eligible_for(call.setting, it.data)]
    if not targets:
        await call.log("No eligible lead for a campaign")
        return items
    n_var = max(1, min(3, int(call.setting("ab_variants", 2) or 2)))
    n_steps = max(1, min(3, int(call.setting("campaign_steps", 1) or 1)))
    ds = str(call.setting("campaigns_dataset", "") or "")
    leads_ds = str(call.setting("leads_dataset", "") or "")
    conn = connection_of(call.setting, "instantly_connection")
    day = utcnow().strftime("%Y-%m-%d")
    name = f"{sender.company or sender.name or 'Outreach'} outreach {day}"
    leads = [campaign_lead(it.data) for it in targets]
    cid = campaign_id_for(name, [str(it.data.get("lead_id") or it.data.get("email")) for it in targets])

    existing: dict[str, Any] = {}
    if ds:
        rows = await call.tool("dataset.query", summary=lambda r: {"records": len(r)}, dataset_id=ds, limit=5000)
        existing = next((r for r in rows or [] if r.get("campaign_id") == cid), {})
    if existing.get("status") in ("created", "active"):
        await call.log(f"Campaign {cid} was already created in Instantly")
        return items
    variants = load_variants(existing.get("variants")) if existing.get("status") == "draft" else None
    source = "earlier draft"
    if not variants:
        variants, source = await write_variants(call, sender, n_var)
        variants += [{"label": f["label"], "subject": f["subject"], "body": html_body(f["text"]), "delay_days": f["delay_days"],
                      "source": "template"} for f in followup_steps(sender, n_steps)]
    first = [v for v in variants if not v.get("delay_days")]
    followups = [v for v in variants if v.get("delay_days")]
    stats = call.shared.setdefault("outreach_results", {})
    stats["campaign"] = {"campaign_id": cid, "name": name, "leads": len(leads), "variants": len(first), "followups": len(followups),
                         "status": "draft"}
    row = {"campaign_id": cid, "name": name, "provider": "instantly", "status": "draft", "leads": len(leads),
           "variants": [json.dumps(v, ensure_ascii=False) for v in variants], "created_at": utcnow().isoformat()}
    if ds:
        await call.tool("dataset.upsert", summary=lambda c: c, dataset_id=ds, records=[(row, None)])
    for it in targets:
        it.data["campaign_id"] = cid
    await call.log(f"Campaign '{name}' drafted: {len(first)} variant(s) ({source}), {len(followups)} follow-up(s), {len(leads)} lead(s)")
    if not conn:
        note = "No Instantly connection configured: the campaign was saved as a draft and nothing was created"
        call.notes.append(note)
        await call.log(note, "warn")
        return items
    if not await call.gate("outreach", pending=len(leads), what=f"create the outreach campaign '{name}' with {len(leads)} lead(s)"):
        return items
    activate = bool(call.setting("activate_campaign", False))
    extra: dict[str, Any] = {}
    if followups:
        extra["steps"] = [{"delay": 0, "variants": [{"subject": v["subject"], "body": v["body"]} for v in first]},
                          *({"delay": v["delay_days"], "variants": [{"subject": v["subject"], "body": v["body"]}]} for v in followups)]
    try:
        res = await call.tool("campaign.create", summary=lambda r: {"status": r.get("status"), "leads_added": r.get("leads_added")},
                              connection_id=conn, name=name, variants=[{"subject": v["subject"], "body": v["body"]} for v in first],
                              leads=leads, activate=activate, **extra)
        status = "active" if activate else "created"
        row.update(status=status, external_id=str(res.get("campaign_id") or ""))
        lead_status = "campaign_active" if activate else "campaign_created"
        stats["campaign"].update(status=status, leads_added=res.get("leads_added"))
    except (DeliveryError, FetchError, JobError, ValueError) as exc:
        row.update(status="failed")
        stats["campaign"].update(status="failed", error=str(exc)[:200])
        lead_status = ""
        for it in targets:
            call.flag(it, "campaign_failed")
        await call.log(f"Campaign creation failed: {str(exc)[:200]}", "warn")
    if ds:
        await call.tool("dataset.upsert", summary=lambda c: c, dataset_id=ds,
                        records=[({k: row[k] for k in ("campaign_id", "status", "external_id") if row.get(k)}, None)])
    if lead_status:
        if leads_ds:
            rows = [({"lead_id": it.data["lead_id"], "outreach_status": lead_status}, it.data.get("source_url")) for it in targets
                    if it.data.get("lead_id") and it.data.get("outreach_status") not in ("sent", "failed")]
            if rows:
                await call.tool("dataset.upsert", summary=lambda c: c, dataset_id=leads_ds, records=rows)
        for it in targets:
            if it.data.get("outreach_status") not in ("sent", "failed"):
                it.data["outreach_status"] = lead_status
    await call.log(f"Campaign {row['status']}" + (f" in Instantly ({row.get('external_id')})" if row.get("external_id") else ""))
    return items


def load_variants(raw: Any) -> list[dict[str, Any]] | None:
    """The dataset keeps a list field as strings: each variant is stored as one JSON string."""
    out = []
    for v in raw or []:
        try:
            d = json.loads(v) if isinstance(v, str) else v
        except ValueError:
            return None
        if not isinstance(d, dict) or not d.get("subject") or not d.get("body"):
            return None
        out.append(d)
    return out or None


async def write_variants(call: AgentCall, sender: Sender, n: int) -> tuple[list[dict[str, Any]], str]:
    facts = sender.facts_text()

    def check(out: VariantsOut) -> list[str]:
        problems = [] if len(out.variants) == n else [f"write exactly {n} variant(s)"]
        for i, v in enumerate(out.variants, 1):
            problems += [f"variant {i}: {p}" for p in validate_variant_text(v.subject.strip(), v.body.strip(), facts)]
        return problems

    prompt = (f"Write {n} different cold-email variants (A/B test) for this sender. Use ONLY these facts.\n"
              f"Sender: {sender.name or 'the team'} at {sender.company or 'the company'}\n"
              f"Offer: {sender.offer or '(none given: do not describe an offer)'}\nTone: {sender.tone}\n"
              "Each variant has a subject and a body of one or two short paragraphs. You may use the placeholders {{first_name}} and "
              "{{company_name}} (nothing else). No greeting, no sign-off, no unsubscribe line, no numbers, links or claims.")
    try:
        out = await call.model(task="leadgen_campaign_variants", prompt=prompt, schema=VariantsOut, role="writer", temperature=0.4,
                               validate=check, context={"n": n, "sender": {"name": sender.name, "company": sender.company,
                                                                          "offer": sender.offer, "tone": sender.tone}})
        pairs, source = [(v.subject.strip(), v.body.strip()) for v in out.variants], "model"
    except BudgetExceeded:
        raise
    except (JobError, ValueError) as exc:
        pairs = [(v["subject"], v["body"]) for v in campaign_variants_template(sender, n)]
        source = "template"
        await call.log(f"Template campaign variants used: {str(exc)[:160]}", "warn")
    return [{"label": "ABC"[i], "subject": clip(s, 70), "body": html_body(campaign_body(b, sender)), "delay_days": 0, "source": source}
            for i, (s, b) in enumerate(pairs)], source
