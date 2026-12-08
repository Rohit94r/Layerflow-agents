"""gsc_insights: what to do next, from the site's REAL Google Search Console data. No model: counting and thresholds.

Every (query, page) row of the last 28 days is classified by rules:
  striking_distance  average position 5-20 with enough impressions: one push from page 1 (improve the page, add depth)
  low_ctr            position <= 10 but CTR far below the usual curve: rewrite the title and meta description
  content_gap        impressions but no page ranks in the top 20: write a new article for it
Rows are saved to the opportunities dataset (Excel-ready) with the action to take. The best striking-distance and gap
queries become plan items (blog topics) so the writers work on what searchers already want. Not connected -> says so."""

from __future__ import annotations

from typing import Any

from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem
from aentazo.services.slug import slugify

# Typical organic CTR by position (broad industry averages); a page far below its curve has a snippet problem.
CTR_CURVE = {1: 0.28, 2: 0.15, 3: 0.11, 4: 0.08, 5: 0.06, 6: 0.05, 7: 0.04, 8: 0.03, 9: 0.025, 10: 0.02}


def classify(row: dict[str, Any], min_impr: int) -> dict[str, Any] | None:
    pos, impr, ctr = float(row.get("position") or 0), int(row.get("impressions") or 0), float(row.get("ctr") or 0)
    if impr < min_impr or pos <= 0:
        return None
    if pos <= 10 and ctr < 0.6 * CTR_CURVE[max(1, min(10, round(pos)))]:
        return {"opportunity": "low_ctr", "action": "Rewrite the title tag and meta description to win more clicks", "score": impr * (0.6 * CTR_CURVE[max(1, min(10, round(pos)))] - ctr)}
    if 5 <= pos <= 20:
        return {"opportunity": "striking_distance", "action": "Improve this page for the query: add the missing depth, FAQ and internal links", "score": impr * (21 - pos) / 16}
    if pos > 20:
        return {"opportunity": "content_gap", "action": "Write a dedicated article for this query", "score": impr / 4}
    return None


def analyse(rows: list[dict[str, Any]], min_impr: int) -> list[dict[str, Any]]:
    out = []
    for r in rows:
        c = classify(r, min_impr)
        if c:
            score = c.pop("score")
            out.append({**r, **c, "priority": max(1, min(100, int(round(score))))})
    out.sort(key=lambda x: (-x["priority"], x.get("query", "")))
    return out


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    res = await call.tool("gsc.query", summary=lambda r: {"connected": r["connected"], "rows": len(r["rows"])}, dimensions=["query", "page"],
                          days=int(call.setting("gsc_days", 28)), rows=int(call.setting("gsc_rows", 1000)))
    if not res["connected"]:
        await call.log("Search Console is not connected; using website and news research only", "warn")
        call.notes.append("Connect Google Search Console (Connections) so the team can use your real queries and rankings")
        return items
    rows = res["rows"]
    found = analyse(rows, int(call.setting("gsc_min_impressions", 50)))
    totals = {"clicks": sum(r["clicks"] for r in rows), "impressions": sum(r["impressions"] for r in rows)}
    call.shared["gsc"] = {"property": res["property"], "rows": len(rows), **totals,
                          "striking_distance": sum(1 for f in found if f["opportunity"] == "striking_distance"),
                          "low_ctr": sum(1 for f in found if f["opportunity"] == "low_ctr"),
                          "content_gap": sum(1 for f in found if f["opportunity"] == "content_gap")}
    dataset = call.setting("gsc_dataset", "")
    if dataset and found:
        recs = [({"key": f"{f.get('query')}|{f.get('page')}", "query": f.get("query"), "page": f.get("page"), "clicks": f["clicks"],
                  "impressions": f["impressions"], "ctr": round(f["ctr"] * 100, 2), "position": f["position"], "opportunity": f["opportunity"],
                  "action": f["action"], "priority": f["priority"]}, res["property"]) for f in found[:500]]
        await call.tool("dataset.upsert", summary=lambda r: dict(r), dataset_id=dataset, records=recs)
    await call.log(f"Search Console: {len(rows)} rows, {len(found)} opportunities ({call.shared['gsc']['striking_distance']} near page 1, "
                   f"{call.shared['gsc']['low_ctr']} low CTR, {call.shared['gsc']['content_gap']} gaps)")
    topics, seen = [], set()
    for f in found:
        if f["opportunity"] == "low_ctr" or not f.get("query"):
            continue
        key = slugify(f["query"])
        if key in seen:
            continue
        seen.add(key)
        topics.append(FlowItem(title=f["query"], data={"plan_item": True, "from_gsc": True, "keyword": f["query"], "keywords": [f["query"]],
                                                       "cluster_id": f"gsc-{key}", "page_type": "blog", "intent": "informational", "priority": f["priority"],
                                                       "idea_source": "search_console", "gsc": {k: f[k] for k in ("clicks", "impressions", "position")}}))
        if len(topics) >= int(call.setting("gsc_topics", 5)):
            break
    return [*items, *topics]
