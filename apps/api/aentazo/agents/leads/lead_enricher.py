"""Lead Enricher (lead_enricher), the lead's own step after enrich_email → enrich_company → maps_enrich.

Waterfall per field: the lead's own source → its own website (enrich_company) → directory / Maps listing (maps_enrich) →
a configured provider (none exists yet: recorded as "skipped"). This step closes the waterfall: it normalises the phone to
E.164 (aentazo.leads.phone, default_country), lists every fact that is still empty in `missing_fields`, records the
provider attempt, and writes the leads (enrichment fields only) and one enrichment-log row per attempt. The log row id is
a stable hash of lead + field + step, so a re-run updates a row instead of duplicating it. A fact that was not found stays
empty: nothing is invented and no value from a more direct source is ever overwritten."""

from __future__ import annotations

from typing import Any

from aentazo.harness.context import AgentCall
from aentazo.leads.enrich import add_attempts, attempt, attempt_id, ensure_lead_id, is_empty, missing_fields
from aentazo.leads.phone import normalize_phone
from aentazo.leads.queue import pull_new
from aentazo.platform.flow import FlowItem

LEAD_ROW_KEYS = ("lead_id", "name", "company", "source_url", "email", "email_status", "phone", "phone_normalized", "website", "city",
                 "industry", "company_size", "linkedin_url", "maps_url", "missing_fields", "enrichment_attempts")


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    items = await pull_new(call, items)  # `new` leads saved by the Maps / intent finders (or an earlier run) join this run
    country = str(call.setting("default_country", "IN") or "IN")
    leads_ds = str(call.setting("leads_dataset", "") or "")
    log_ds = str(call.setting("enrichment_dataset", "") or "")
    lead_rows: list[tuple[dict[str, Any], str | None]] = []
    log_rows: list[tuple[dict[str, Any], str | None]] = []
    found = still_missing = 0
    coverage: dict[str, int] = {}
    for it in items:
        d = it.data
        lid = ensure_lead_id(it)
        if d.get("phone"):
            d["phone_normalized"] = normalize_phone(d["phone"], country)
        if d.get("email") and not d.get("email_status"):
            d["email_status"] = "unknown"
        missing = missing_fields(d)
        if missing:
            add_attempts(it, *(attempt(f, "provider", "none", "skipped") for f in missing))
        d["missing_fields"] = missing
        for f in missing:
            coverage[f] = coverage.get(f, 0) + 1
        still_missing += bool(missing)
        attempts = [a for a in d.get("enrichment_attempts") or [] if isinstance(a, dict)]
        found += sum(1 for a in attempts if a.get("outcome") == "found" and a.get("step") != "dns")
        lead_rows.append(({k: d.get(k) for k in LEAD_ROW_KEYS if not is_empty(d.get(k))} | {"lead_id": lid, "missing_fields": missing}, d.get("source_url") or it.url))
        for a in attempts:
            log_rows.append(({"attempt_id": attempt_id(lid, a["field"], a["step"]), "lead_id": lid, **a}, a.get("source_url")))
    if leads_ds and lead_rows:
        await call.tool("dataset.upsert", summary=lambda c: c, dataset_id=leads_ds, records=lead_rows,
                        clear=["missing_fields"])  # a lead that is now fully enriched gets an empty list, not a stale one
    if log_ds and log_rows:
        await call.tool("dataset.upsert", summary=lambda c: c, dataset_id=log_ds, records=log_rows)
    call.shared["report_facts"] = {"leads_enriched": len(items), "leads_with_missing_facts": still_missing, "facts_found": found,
                                   "missing_by_field": coverage, "attempts_logged": len(log_rows)}
    await call.log(f"{len(items)} lead(s) enriched: {found} fact(s) found, {still_missing} lead(s) still missing facts")
    return items
