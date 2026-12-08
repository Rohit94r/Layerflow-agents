"""Structured Extractor (@self step): the final decision on every extracted value, then one dataset row per page (or per row element).

The team before it did the reading: url_source → page_fetch → html_extract → selector_extract (CSS rules, then JSON-LD / microdata /
Open Graph) → ai_extract (the model, only when a requested field is still empty). Here the rules win: a model value is kept only
for a field the rules left empty AND only when it can be seen in the page text (numbers by their digits, lists item by item), exactly
like the local-facts rule. Everything else the model said is dropped and counted in the report.

Each row has `source_url`, a `key` (the value of the `key_field` setting, default the page URL; row mode adds #n so rows of one page do
not collide), the extracted fields, `field_sources` (css / JSON-LD / microdata / Open Graph / model per field) and `missing_fields`.
Rows are upserted into `records_dataset` (use a dataset whose key field is `key`). A page without any value is reported, not saved."""

from __future__ import annotations

from collections import Counter
from typing import Any

from aentazo.core.db import utcnow
from aentazo.harness.context import AgentCall
from aentazo.platform.extract import PAGE_TEXT_CAP, page_text
from aentazo.platform.flow import FlowItem
from aentazo.scraper.rules import field_key, parse_rules
from aentazo.scraper.text import grounded

BASE_COLUMNS = {"key", "url", "source_url", "title", "extracted_at", "field_sources", "missing_fields", "row_index"}


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    rules, _problems = parse_rules(call.setting("selectors", ""))
    names = [field_key(n) for n in call.setting("extract_fields", []) or [] if str(n).strip()]
    asked = list(dict.fromkeys([r["field"] for r in rules] + names))
    key_field = field_key(str(call.setting("key_field", "url") or "url"))
    dataset = str(call.setting("records_dataset", "") or "")
    cache: dict[str, str] = call.scratch.get("html") or {}
    now = utcnow().isoformat(timespec="seconds")

    out: list[FlowItem] = []
    records: list[tuple[dict[str, Any], str]] = []
    skipped: Counter[str] = Counter()
    dropped: list[str] = []
    seen_keys: set[str] = set()
    filled: Counter[str] = Counter()
    for it in items:
        if not it.url or it.data.get("passthrough"):
            continue
        if it.data.get("fetched") is False:
            skipped["blocked by robots.txt" if it.data.get("blocked_by_robots") else "could not be fetched"] += 1
            continue
        if "rule_fields" not in it.data:
            continue  # not read by the rules (no fields configured, or no row matched)
        text = it.text if it.data.get("row_index") else page_text(cache.get(it.url) or cache.get(it.data.get("final_url") or "") or "", PAGE_TEXT_CAP)
        values = dict(it.data["rule_fields"])
        sources = dict(it.data.get("field_sources") or {})
        for k, v in (it.data.get("fields") or {}).items():
            if k in values or v in (None, "", []):
                continue
            if grounded(v, text):
                values[k], sources[k] = v, "model"
            else:
                dropped.append(f"{k} on {it.url}")
        if not values:
            skipped["no value found"] += 1
            continue
        row = {"url": it.url, "source_url": it.url, "title": it.data.get("page_title") or it.title, **values}
        if "row_index" in it.data:
            row["row_index"] = it.data["row_index"]
        key = str(values.get(key_field) or "").strip() if key_field != "url" else ""
        if not key:
            if key_field != "url":
                skipped["key field empty (page URL used)"] += 1
            key = it.url + (f"#{it.data['row_index']}" if "row_index" in it.data else "")
        if key in seen_keys:
            skipped["duplicate key in this run"] += 1
            continue
        seen_keys.add(key)
        row.update(key=key, extracted_at=now, field_sources=", ".join(f"{k}: {s}" for k, s in sources.items()),
                   missing_fields=[f for f in asked if f not in values])
        for k in values:
            filled[k] += 1
        it.data = {**{k: v for k, v in it.data.items() if k in ("final_url", "http_status", "fetched")}, **row, "fields": values}
        it.text = ""
        out.append(it)
        records.append((row, it.url))

    saved = None
    if dataset and records:
        saved = await call.tool("dataset.upsert", summary=lambda r: dict(r), dataset_id=dataset, records=records)
    elif records:
        call.notes.append("No records dataset configured: the rows are on this run only")
    if dropped:
        call.notes.append(f"{len(dropped)} model value(s) were dropped because the page text does not show them")
        await call.log(f"Dropped {len(dropped)} model value(s) not found in the page text: " + "; ".join(dropped[:5]), "warn")
    if not asked:
        call.notes.append("No fields configured: add selector rules or field names to extract")
    report = [f"# {call.primary.name}", "", f"- Rows: **{len(out)}**"]
    report += [f"- Skipped ({why}): **{n}**" for why, n in skipped.items()]
    if saved:
        report.append(f"- Dataset: {saved.get('created', 0)} new, {saved.get('updated', 0)} updated, {saved.get('skipped', 0)} skipped")
    if asked:
        report += ["", "## Field coverage", ""] + [f"- {f}: {filled[f]} of {len(out)} row(s)" for f in asked]
    call.output("report", "\n".join(report))
    await call.log(f"{len(out)} row(s) extracted" + (f"; skipped: {dict(skipped)}" if skipped else ""))
    return out
