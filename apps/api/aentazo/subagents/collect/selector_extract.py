"""selector_extract: rows from pages by rules first (the model, if any, only fills what the rules could not).

For every fetched page (HTML from the team's scratch space) it applies the CSS rules of the `selectors` setting
(field | selector | attribute | many) and then reads what the page itself publishes: JSON-LD, microdata and Open Graph
(`include_structured`, on by default). With `row_selector`, every element matching it becomes its own row and the rules run
inside it (product cards, table rows). Results: item.data.rule_fields, item.data.field_sources (css / JSON-LD / microdata / Open
Graph per field) and `fields_complete` when every name in `extract_fields` already has a value, so the model step skips the page.
Invalid selectors are reported in the run notes, never ignored. Pages that were not fetched pass through unchanged."""

from __future__ import annotations

from typing import Any

from aentazo.harness.context import AgentCall
from aentazo.platform.extract import PAGE_TEXT_CAP, parse_html, select
from aentazo.platform.flow import FlowItem
from aentazo.scraper.rules import apply_rules, field_key, parse_rules, structured_for
from aentazo.services.text import normalize_space


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    rules, problems = parse_rules(call.setting("selectors", ""))
    for p in problems:
        call.notes.append(p)
        await call.log(p, "warn")
    names = [field_key(n) for n in call.setting("extract_fields", []) or [] if str(n).strip()]
    wanted = list(dict.fromkeys([r["field"] for r in rules] + names))
    row_selector = str(call.setting("row_selector", "") or "").strip()
    structured = bool(call.setting("include_structured", True))
    if not wanted:
        call.notes.append("No fields configured: add selector rules or field names to extract")
        await call.log("No selector rules or field names: nothing to extract", "warn")
        return items
    cache: dict[str, str] = call.scratch.get("html") or {}
    out: list[FlowItem] = []
    pages = rows = empty = 0
    for it in items:
        if not it.url or it.data.get("passthrough") or it.data.get("fetched") is False:
            out.append(it)
            continue
        await call.check_cancel()
        html = cache.get(it.url) or cache.get(it.data.get("final_url") or "")
        if html is None:
            out.append(it)
            continue
        pages += 1
        base = it.data.get("final_url") or it.url
        tree = parse_html(html)
        try:
            if row_selector:
                nodes = select(tree, row_selector)
                made = 0
                for i, node in enumerate(nodes, 1):
                    vals = apply_rules(node, rules, base)
                    if not vals:
                        continue
                    made += 1
                    out.append(FlowItem(title=it.title, url=it.url, text=normalize_space(node.text_content())[:PAGE_TEXT_CAP],
                                        data={**_base(it), "row_index": i, "rule_fields": vals,
                                              "field_sources": {k: "css" for k in vals},
                                              "fields_complete": all(n in vals for n in names)}))
                rows += made
                if not made:
                    empty += 1
                    await call.log(f"No row matched '{row_selector}' on {it.url}", "warn")
                continue
            vals = apply_rules(tree, rules, base)
            sources: dict[str, str] = {k: "css" for k in vals}
            if structured:
                found, src = structured_for(tree, [w for w in wanted if w not in vals])
                vals.update(found)
                sources.update(src)
        except ValueError as exc:  # a selector that cannot run on this page is a configuration problem
            call.notes.append(str(exc))
            await call.log(str(exc), "warn")
            out.append(it)
            continue
        it.data.update(rule_fields=vals, field_sources=sources, fields_complete=all(n in vals for n in names))
        rows += 1
        out.append(it)
    if empty:
        call.notes.append(f"{empty} page(s) had no element matching the row selector '{row_selector}'")
    await call.log(f"Rules read {pages} page(s) into {rows} row(s)")
    return out


def _base(it: FlowItem) -> dict[str, Any]:
    keep = ("final_url", "http_status", "fetched", "content_type", "bytes")
    return {k: it.data[k] for k in keep if k in it.data} | {"source": "page", "page_title": it.title}
