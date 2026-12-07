"""Internal Linking (@self step): link graph of the live site (sitemap_read → page_fetch) + the page plan.

  * new pages of this run (items without data.discovered_via) get an anchor plan: data.internal_links =
    [{href, anchor, reason}] to their hub, sibling city pages and related published articles (descriptive anchors);
  * live pages get inbound link counts, orphan detection and hub ↔ city gaps (data.link_issues).
When the run carried new pages, those are the output; otherwise (site audit runs) the live pages are."""

from __future__ import annotations

from typing import Any

from aentazo.harness.context import AgentCall
from aentazo.seo import linking
from aentazo.platform.flow import FlowItem


def _is_site_page(it: FlowItem) -> bool:
    return bool(it.data.get("discovered_via")) and not it.formats and not it.content_id


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    html_by_url: dict[str, str] = dict(call.scratch.get("html") or {})
    graph = linking.build_graph(html_by_url)
    counts = linking.inbound(graph)
    orphan_set = set(linking.orphans(graph))
    plan_rows: list[dict[str, Any]] = []
    ds = call.setting("page_plan_dataset", "")
    if ds:
        plan_rows = await call.tool("dataset.query", summary=lambda r: {"records": len(r)}, dataset_id=ds, limit=5000)
    gaps = linking.hub_spoke_gaps(plan_rows, graph)
    gaps_by_url: dict[str, list[dict[str, str]]] = {}
    for g in gaps:
        gaps_by_url.setdefault(linking.canon(g["url"]), []).append(g)
    content = await call.tool("content.list", summary=lambda r: {"items": len(r)}, status="published", limit=500)

    new_items: list[FlowItem] = []
    site_pages: dict[str, FlowItem] = {}
    for it in items:
        if _is_site_page(it):
            key = linking.canon(it.url or it.data.get("url") or it.id)
            prev = site_pages.get(key)
            if prev is None or len(it.data) > len(prev.data):
                site_pages[key] = it
        else:
            new_items.append(it)

    limit = int(call.setting("max_links_per_item", 5))
    planned = 0
    for it in new_items:
        links = linking.anchor_plan(it.data, it.title, plan_rows, content or [], limit=limit)
        it.data["internal_links"] = links
        it.data["orphan"] = False
        target = it.data.get("target_url") or it.data.get("canonical")
        it.data["link_from"] = [it.data["parent_url"]] if it.data.get("parent_url") and target else []
        planned += len(links)
        if not links:
            call.flag(it, "no_internal_links")
    for key, it in site_pages.items():
        it.data["inbound_links"] = counts.get(key, 0)
        it.data["orphan"] = key in orphan_set
        it.data["link_issues"] = gaps_by_url.get(key, [])
        it.data.setdefault("internal_links", [])
        if it.data["orphan"]:
            call.flag(it, "orphan")

    lines = ["# Internal links", "", f"{len(graph)} live page(s) in the link graph · {len(orphan_set)} orphan(s) · "
             f"{len(gaps)} hub/city gap(s) · {planned} link(s) planned for {len(new_items)} new page(s)", ""]
    if orphan_set:
        lines += ["## Orphan pages (no internal link points to them)", ""] + [f"- {u}" for u in sorted(orphan_set)[:30]] + [""]
    if gaps:
        lines += ["## Hub and city pages that should link to each other", ""] + [f"- {g['evidence']}" for g in gaps[:30]] + [""]
    for it in new_items:
        if it.data["internal_links"]:
            lines += [f"## Links for: {it.title[:90]}", ""] + [f"- [{lk['anchor']}]({lk['href']}) — {lk['reason']}" for lk in it.data["internal_links"]] + [""]
    call.output("report", "\n".join(lines).strip())
    call.shared["internal_links"] = {"pages": len(graph), "orphans": len(orphan_set), "gaps": len(gaps), "planned_links": planned}
    await call.log(f"Link graph of {len(graph)} page(s): {len(orphan_set)} orphan(s), {len(gaps)} gap(s); {planned} link(s) planned")
    return new_items if new_items else list(site_pages.values())
