"""duplicate_check: is this item a near copy of something the workspace already has (or of another item in the same
batch)? Text: 5-word shingle containment; titles: SimHash fingerprint distance. Same input → same verdict."""

from __future__ import annotations

from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem
from aentazo.services.dedupe import fingerprint, is_title_duplicate
from aentazo.services.text import containment, shingles


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    threshold = float(call.setting("duplicate_threshold", 0.6))
    existing = await call.tool("content.list", summary=lambda r: {"items": len(r)}, limit=int(call.setting("duplicate_window", 300)),
                               with_text=True)
    corpus = [(c, shingles(c.get("text") or ""), fingerprint(str(c.get("title") or ""))) for c in existing or []]
    batch: list[tuple[FlowItem, set[str], str]] = []
    flagged = 0
    for it in items:
        body = it.main_body()
        sh = shingles(body)
        fp = fingerprint(it.title)
        best_sim, best = 0.0, None
        for c, csh, cfp in corpus:
            if it.content_id and c.get("id") == it.content_id:
                continue
            sim = containment(sh, csh)
            if is_title_duplicate(fp, cfp):
                sim = max(sim, threshold)
            if sim > best_sim:
                best_sim, best = sim, {"id": c.get("id"), "title": c.get("title"), "slug": c.get("slug")}
        for other, osh, ofp in batch:
            sim = containment(sh, osh)
            if is_title_duplicate(fp, ofp):
                sim = max(sim, threshold)
            if sim > best_sim:
                best_sim, best = sim, {"id": other.content_id, "title": other.title, "slug": None}
        dup = best_sim >= threshold
        it.data["duplicate"] = {"is_duplicate": dup, "of": best if dup else None, "similarity": round(best_sim, 3)}
        if dup:
            flagged += 1
            call.flag(it, "duplicate")
        batch.append((it, sh, fp))
    await call.log(f"Duplicate check: {flagged} of {len(items)} item(s) duplicate existing content (threshold {threshold:.0%})")
    return items
