"""Web Scraper (web_collector), the lead's own step after url_collect → page_fetch → html_extract → ai_extract.

Keeps only pages that were really read (robots.txt refusals and errors are reported, not hidden), gives every item its
source URL, and — when a records dataset is set — saves one record per page keyed by its URL with the extracted fields.
A short report lists what was collected, skipped and why."""

from __future__ import annotations

from collections import Counter

from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    kept: list[FlowItem] = []
    skipped: Counter[str] = Counter()
    for it in items:
        if it.data.get("passthrough") or not it.url:
            continue
        if it.data.get("fetched") is False:
            skipped["blocked by robots.txt" if it.data.get("blocked_by_robots") else "could not be fetched"] += 1
            continue
        it.data["source_url"] = it.url
        kept.append(it)
    ds = str(call.setting("records_dataset", "") or "")
    saved = None
    if ds and kept:
        records = [({"url": it.url, "source_url": it.url, "title": it.title, **(it.data.get("fields") or {})}, it.url) for it in kept]
        saved = await call.tool("dataset.upsert", summary=lambda c: c, dataset_id=ds, records=records)
    lines = [f"# {call.primary.name}", "", f"- Pages collected: **{len(kept)}**"]
    lines += [f"- Skipped ({reason}): **{n}**" for reason, n in skipped.items()]
    if saved:
        lines.append(f"- Records: {saved.get('created', 0)} new, {saved.get('updated', 0)} updated, {saved.get('skipped', 0)} skipped")
    lines += ["", "## Sources", ""] + [f"- [{it.title[:90]}]({it.url})" for it in kept[:50]]
    call.output("report", "\n".join(lines))
    await call.log(f"{len(kept)} page(s) collected" + (f"; skipped: {dict(skipped)}" if skipped else ""))
    return kept
