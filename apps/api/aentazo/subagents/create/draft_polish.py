"""draft_polish: last-mile cleanup of the written article. Removes invisible/watermark-style characters and swaps
AI-typical filler ("delve into", "in today's fast-paced world") for plain words. Deterministic 1:1 swaps from
aentazo.seo.polish: nothing is paraphrased or added and numbers are never touched, so the evidence trace stays valid.
Items without an article pass through. The change counts are kept in `item.data.polish`."""

from __future__ import annotations

from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem
from aentazo.seo.polish import polish


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    touched = swaps = hidden = 0
    for it in items:
        md = it.formats.get("article")
        if not md:
            continue
        cleaned, changes = polish(md)
        if not changes:
            continue
        it.formats["article"] = cleaned
        title, _ = polish(it.title)
        it.title = title
        it.data["polish"] = changes
        touched += 1
        hidden += changes.get("invisible", 0)
        swaps += sum(v for k, v in changes.items() if k != "invisible")
    call.shared["polish"] = {"articles_changed": touched, "phrases_replaced": swaps, "invisible_removed": hidden}
    await call.log(f"Polished {touched} article(s): {swaps} filler phrase(s) replaced, {hidden} invisible character(s) removed")
    return items
