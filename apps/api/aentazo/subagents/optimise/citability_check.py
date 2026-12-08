"""citability_check: scores how quotable the finished article is for answer engines (and readers): answer first, clear
and question-style headings, specific attributed figures, dates, short paragraphs, no filler. Report only: it records
`item.data.citability` ({score, checks, missing}) and flags `low_citability` under the threshold, it never rewrites or
blocks. Heuristic, not a prediction of citations. Deterministic (aentazo.seo.geo)."""

from __future__ import annotations

from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem
from aentazo.seo.geo import citability


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    floor = int(call.setting("citability_floor", 50))
    rows = []
    for it in items:
        md = it.formats.get("article") or it.formats.get("blog_post")
        if not md:
            continue
        res = citability(md)
        it.data["citability"] = res
        if res["score"] < floor:
            call.flag(it, "low_citability")
        rows.append({"title": it.title[:80], "score": res["score"], "missing": res["missing"][:3]})
    call.shared["citability"] = rows
    if rows:
        await call.log(f"Citability: {len(rows)} article(s), average {round(sum(r['score'] for r in rows) / len(rows))}/100")
        low = [r for r in rows if r["score"] < floor]
        if low:
            call.notes.append(f"{len(low)} article(s) are weak for answer engines: " + "; ".join(low[0]["missing"][:2]))
    return items
