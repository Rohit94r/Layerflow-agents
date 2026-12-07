"""intent_classify: search intent per keyword from the transparent INTENT_RULES of the keyword researcher.
Deterministic: the same keyword always gets the same intent and the same reason. No model."""

from __future__ import annotations

from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem
from aentazo.platform.kinds.keyword_researcher import intent_of


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    counts: dict[str, int] = {}
    for it in items:
        keyword = str(it.data.get("keyword") or it.title).strip().lower()
        intent, reason = intent_of(keyword)
        it.data["keyword"] = keyword
        it.data["intent"] = intent
        it.data["intent_reason"] = reason
        counts[intent] = counts.get(intent, 0) + 1
    if items:
        await call.log("Intent: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    return items
