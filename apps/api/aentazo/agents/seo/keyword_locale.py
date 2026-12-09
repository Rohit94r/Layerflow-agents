"""Keyword & Locale Engine (@self step): keywords (from keyword_expand + intent_classify [+ competitor_terms]) →
clusters with ONE URL each → doorway-page guard against the client's real local data → page plan.

Pages whose city/course has fewer than `min_local_fields_required` real local fields in the dataset are NOT planned:
they stay in the plan with needs_data=true and the missing fields, so the client sees exactly what data unlocks
them. The keyword map and the page plan are upserted into their datasets; the planned pages flow to the next step."""

from __future__ import annotations

from typing import Any

from aentazo.harness.context import AgentCall
from aentazo.seo import locale
from aentazo.seo.cities import display_name
from aentazo.platform.flow import FlowItem


def _list(value: Any) -> list[str]:
    if isinstance(value, str):
        value = value.splitlines()
    return [str(v).strip() for v in value or [] if str(v).strip()]


def report(pages: list[dict[str, Any]], rows: list[dict[str, Any]], cov: dict[str, Any]) -> str:
    lines = ["# Keyword map & page plan", "",
             f"{len(rows)} keyword(s) · {cov['clusters']} page cluster(s) · {cov['planned']} ready to build · "
             f"{cov['needs_data']} waiting for local data", ""]
    if pages:
        lines += ["| Page | Cluster | Keywords | Priority | Status |", "| --- | --- | --- | --- | --- |"]
        for p in pages[:60]:
            status = "needs data: " + ", ".join(p["missing_fields"]) if p["needs_data"] else "ready"
            lines.append(f"| {p['target_url'] or '-'} | {p['cluster_id']} | {len(p['keywords'])} | {p['priority']} | {status} |")
        lines.append("")
    if cov["missing_by_city"]:
        lines += ["## Local data that would unlock more pages", ""]
        for city, fields in cov["missing_by_city"].items():
            lines.append(f"- {display_name(city)}: add {', '.join(fields)}")
    lines += ["", "Pages are planned only where your own data makes them genuinely local (no doorway pages). Coverage, not "
              "rankings, is what this plan promises."]
    return "\n".join(lines).strip()


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    keywords = []
    for it in items:
        kw = locale.norm_keyword(str(it.data.get("keyword") or it.title))
        if not kw:
            continue
        keywords.append({"keyword": kw, "city": it.data.get("city"), "course": it.data.get("course"),
                         "intent": it.data.get("intent") or "informational", "source": it.data.get("source") or "template"})
    if not keywords:
        return await skip_city_planning(call)

    records: list[dict[str, Any]] = []
    local_ds = call.setting("local_dataset", "")
    if local_ds:
        records = await call.tool("dataset.query", summary=lambda r: {"records": len(r)}, dataset_id=local_ds, limit=5000)
    else:
        await call.log("No local dataset configured: every city page needs real local data before it is planned", "warn")
    required = _list(call.setting("required_local_fields", list(locale.DEFAULT_REQUIRED))) or list(locale.DEFAULT_REQUIRED)
    min_required = int(call.setting("min_local_fields_required", 2))
    patterns = locale.Patterns(site=call.site_url(), listing=str(call.setting("url_pattern", locale.DEFAULT_URL_PATTERN)),
                               guide=str(call.setting("guide_pattern", locale.DEFAULT_GUIDE_PATTERN)),
                               hub=str(call.setting("hub_pattern", locale.DEFAULT_HUB_PATTERN)),
                               city=str(call.setting("city_pattern", locale.DEFAULT_CITY_PATTERN)))
    rows, pages = locale.plan(keywords, records, patterns=patterns, required=required, min_required=min_required)
    cov = locale.coverage(pages)

    kmap = call.setting("keyword_map_dataset", "")
    if kmap:
        res = await call.tool("dataset.upsert", summary=lambda r: dict(r), dataset_id=kmap, records=[
            ({k: r.get(k) for k in ("keyword", "city", "course", "intent", "cluster_id", "target_url", "priority", "source", "needs_data")},
             None) for r in rows])
        await call.log(f"Keyword map: {res.get('created', 0)} new, {res.get('updated', 0)} updated keyword(s)")
    pplan = call.setting("page_plan_dataset", "")
    if pplan:
        res = await call.tool("dataset.upsert", summary=lambda r: dict(r), dataset_id=pplan, records=[
            ({k: p.get(k) for k in ("cluster_id", "primary_keyword", "city", "course", "target_url", "page_type", "keywords", "priority",
                                    "needs_data", "local_fields", "missing_fields", "canonical", "parent_url")}, p["target_url"] or None)
            for p in pages])
        await call.log(f"Page plan: {res.get('created', 0)} new, {res.get('updated', 0)} updated page(s)")

    call.shared["page_plan"] = [{k: p[k] for k in ("cluster_id", "primary_keyword", "city", "course", "page_type", "target_url",
                                                   "needs_data", "missing_fields", "priority")} | {"keywords": len(p["keywords"])}
                                for p in pages]
    call.shared["coverage"] = {k: v for k, v in cov.items() if k != "missing_by_city"} | {"keywords": len(rows)}
    call.output("report", report(pages, rows, cov))
    await call.log(f"{len(rows)} keyword(s) → {cov['clusters']} cluster(s): {cov['planned']} ready, {cov['needs_data']} need local data")

    limit = int(call.setting("max_pages_per_run", 5))
    out = []
    for p in [p for p in pages if not p["needs_data"]][:limit]:
        out.append(FlowItem(title=p["primary_keyword"], text="", data={
            "keyword": p["primary_keyword"], "keywords": p["keywords"], "city": p["city"], "course": p["course"], "intent": p["intent"],
            "cluster_id": p["cluster_id"], "target_url": p["target_url"], "canonical": p["canonical"], "parent_url": p["parent_url"],
            "priority": p["priority"], "needs_data": False, "local_fields": p["local_fields"], "missing_fields": p["missing_fields"],
            "local_data": p["local_data"], "local_records": p["local_records"], "page_type": p["page_type"], "plan_item": True}))
    if not out:
        call.notes.append("No page has enough local data yet; add the missing fields to your dataset to unlock pages")
    return out


async def skip_city_planning(call: AgentCall) -> list[FlowItem]:
    """No city or course keywords: a product, shop or blog site has no city pages. Not an error: the step says why,
    and the Topic Finder plans blogs from the business's own subjects instead."""
    prof = None
    if "workspace.profile" in (call.rctx.agent.tools or []):
        prof = (await call.tool("workspace.profile", summary=lambda r: {"saved": bool(r.get("profile"))})).get("profile")
    if prof and not prof.get("local"):
        why = (f"Your business is not city-based ({prof.get('site_type_label') or prof.get('site_type')}), so city and course "
               "pages are skipped. Blogs are planned from your business's own subjects instead.")
    else:
        why = ("No cities or courses are set, so city pages are skipped this run. Blogs are planned from your website's own "
               "subjects instead. If you do serve specific cities, add them in this agent's settings.")
    await call.log(why)
    call.notes.append(why)
    call.shared["page_plan"] = []
    call.shared["coverage"] = {"clusters": 0, "planned": 0, "needs_data": 0, "keywords": 0, "skipped": True}
    call.output("report", "# Keyword map & page plan\n\n" + why)
    return []
