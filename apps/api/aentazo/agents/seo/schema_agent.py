"""Schema & Structured Data (@self step): validates every JSON-LD block built by jsonld_build against schema.org rules
(required properties, allowed properties, absolute URLs, ISO dates, list positions). Invalid blocks are removed and
reported in data.seo.schema_issues: they are never published. Content that already exists is updated."""

from __future__ import annotations

from aentazo.harness.context import AgentCall
from aentazo.seo import schema as sc
from aentazo.platform.flow import FlowItem


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    valid_total = removed_total = 0
    for it in items:
        seo = it.data.get("seo") if isinstance(it.data.get("seo"), dict) else None
        if seo is None:
            continue
        blocks = seo.get("json_ld")
        if blocks is None:
            seo["schema_issues"] = []
            continue
        results = sc.validate(blocks)
        block_list = blocks if isinstance(blocks, list) else [blocks]
        keep = [block_list[r["index"]] for r in results if not r["issues"]]
        issues = [f"{r['type']}: {msg}" for r in results for msg in r["issues"]]
        removed = len(block_list) - len(keep)
        seo["json_ld"] = keep
        seo["schema_issues"] = issues
        it.data["seo"] = seo
        valid_total += len(keep)
        removed_total += removed
        if removed:
            call.flag(it, "schema_invalid")
            await call.log(f"'{it.title[:60]}': removed {removed} invalid JSON-LD block(s): {issues[0][:160]}", "warn")
        if it.content_id:
            await call.tool("content.save", summary=lambda cid: {"content_id": cid}, item=it)
    await call.log(f"Structured data: {valid_total} valid block(s)" + (f", {removed_total} removed" if removed_total else ""))
    return items
