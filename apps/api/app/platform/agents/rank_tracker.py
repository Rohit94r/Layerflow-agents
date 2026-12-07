"""rank_tracker (SEO Room): the daily "what is good, what is bad" from real Google Search Console data.

Compares the last `days` days of search performance with the `days` before them (Search Console data lags ~3 days, so the
window ends 3 days ago) and answers what an SEO lead asks every morning:

 - Totals: clicks, impressions, CTR and average position, and how each moved.
 - Winners / losers: queries that gained or lost ground.
 - Striking distance: queries sitting at positions 8-20 with real impressions, the cheapest wins (a better article or an
   internal link moves them onto page 1). They are added to the keyword backlog as new keywords (source "gsc"), so the
   next daily article targets them.
 - Low CTR: queries already in the top 5 that are ignored, so the title and meta description need rewriting.
 - Decaying pages: pages that lost a large share of their clicks, candidates for a content refresh.

Output: one report item (markdown + structured data); with a `dataset` set, new opportunities are saved to it. Deterministic:
no model is used, so every number can be traced to Search Console."""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from typing import Any

from app.core.db import utcnow
from app.platform.agents.dataset_builder import load_dataset
from app.platform.agents.keyword_researcher import intent_of
from app.platform.flow import FlowItem
from app.platform.tools import invoke

LAG_DAYS = 3


def aggregate(rows: list[dict[str, Any]], key_index: int) -> dict[str, dict[str, float]]:
    """Group Search Analytics rows by one dimension. Position is impression-weighted, as Search Console reports it."""
    acc: dict[str, dict[str, float]] = defaultdict(lambda: {"clicks": 0.0, "impressions": 0.0, "pos_x_imp": 0.0})
    for r in rows:
        keys = r.get("keys") or []
        if len(keys) <= key_index:
            continue
        a = acc[keys[key_index]]
        imp = float(r.get("impressions") or 0)
        a["clicks"] += float(r.get("clicks") or 0)
        a["impressions"] += imp
        a["pos_x_imp"] += float(r.get("position") or 0) * imp
    for a in acc.values():
        a["position"] = a["pos_x_imp"] / a["impressions"] if a["impressions"] else 0.0
        a["ctr"] = a["clicks"] / a["impressions"] if a["impressions"] else 0.0
    return acc


def totals(agg: dict[str, dict[str, float]]) -> dict[str, float]:
    clicks = sum(a["clicks"] for a in agg.values())
    imp = sum(a["impressions"] for a in agg.values())
    pos = sum(a["pos_x_imp"] for a in agg.values()) / imp if imp else 0.0
    return {"clicks": clicks, "impressions": imp, "ctr": clicks / imp if imp else 0.0, "position": pos}


def _pct(now: float, before: float) -> float | None:
    return round(100 * (now - before) / before, 1) if before else None


def analyse(now: dict[str, dict[str, float]], before: dict[str, dict[str, float]], *, min_impressions: int, brand: list[str]) -> dict[str, Any]:
    def is_brand(q: str) -> bool:
        return any(b.lower() in q.lower() for b in brand if b)

    winners, losers, striking, low_ctr = [], [], [], []
    for q, a in now.items():
        if is_brand(q) or a["impressions"] < min_impressions:
            continue
        b = before.get(q)
        if b and b["impressions"] >= min_impressions:
            moved = b["position"] - a["position"]  # positive = better
            if moved >= 3:
                winners.append({"query": q, "position": round(a["position"], 1), "was": round(b["position"], 1), "clicks": int(a["clicks"])})
            elif moved <= -3 or (b["clicks"] >= 5 and a["clicks"] <= b["clicks"] * 0.6):
                losers.append({"query": q, "position": round(a["position"], 1), "was": round(b["position"], 1), "clicks": int(a["clicks"]), "clicks_was": int(b["clicks"])})
        if 8 <= a["position"] <= 20:
            striking.append({"query": q, "position": round(a["position"], 1), "impressions": int(a["impressions"]), "clicks": int(a["clicks"])})
        if a["position"] <= 5 and a["ctr"] < 0.02 and a["impressions"] >= max(min_impressions, 100):
            low_ctr.append({"query": q, "position": round(a["position"], 1), "impressions": int(a["impressions"]), "ctr": round(a["ctr"] * 100, 2)})
    winners.sort(key=lambda x: x["was"] - x["position"], reverse=True)
    losers.sort(key=lambda x: x["was"] - x["position"])
    striking.sort(key=lambda x: -x["impressions"])
    low_ctr.sort(key=lambda x: -x["impressions"])
    return {"winners": winners[:15], "losers": losers[:15], "striking_distance": striking[:30], "low_ctr": low_ctr[:15]}


def decaying_pages(now: dict[str, dict[str, float]], before: dict[str, dict[str, float]], *, min_clicks: int = 10) -> list[dict[str, Any]]:
    out = []
    for page, b in before.items():
        a = now.get(page, {"clicks": 0.0, "impressions": 0.0, "position": 0.0})
        if b["clicks"] >= min_clicks and a["clicks"] <= b["clicks"] * 0.7:
            out.append({"page": page, "clicks": int(a["clicks"]), "clicks_was": int(b["clicks"]), "change_pct": _pct(a["clicks"], b["clicks"])})
    return sorted(out, key=lambda x: x["change_pct"] or 0)[:15]


def _delta(label: str, now: float, before: float, fmt: str, invert: bool = False) -> str:
    pct = _pct(now, before)
    if pct is None:
        return f"- {label}: **{now:{fmt}}**"
    good = (pct < 0) if invert else (pct > 0)
    arrow = "▲" if pct > 0 else "▼" if pct < 0 else "•"
    return f"- {label}: **{now:{fmt}}** ({arrow} {abs(pct)}% vs previous period{' — good' if good and abs(pct) >= 5 else ' — watch' if not good and abs(pct) >= 5 else ''})"


def report_markdown(site: str, days: int, t_now: dict, t_before: dict, res: dict[str, Any], decaying: list[dict], saved: int) -> str:
    lines = [f"# Search performance — {site}", "", f"Last {days} days vs the {days} days before (Google Search Console, data ends {LAG_DAYS} days ago).", "",
             _delta("Clicks", t_now["clicks"], t_before["clicks"], ",.0f"), _delta("Impressions", t_now["impressions"], t_before["impressions"], ",.0f"),
             f"- CTR: **{t_now['ctr'] * 100:.2f}%** (before {t_before['ctr'] * 100:.2f}%)",
             f"- Average position: **{t_now['position']:.1f}** (before {t_before['position']:.1f}; lower is better)", ""]
    if res["winners"]:
        lines += ["## Good: moving up", ""] + [f"- {w['query']} — position {w['was']} → {w['position']}" for w in res["winners"][:10]] + [""]
    if res["losers"]:
        lines += ["## Bad: losing ground", ""] + [f"- {x['query']} — position {x['was']} → {x['position']}, clicks {x['clicks_was']} → {x['clicks']}" for x in res["losers"][:10]] + [""]
    if decaying:
        lines += ["## Pages losing traffic (refresh candidates)", ""] + [f"- {d['page']} — clicks {d['clicks_was']} → {d['clicks']} ({d['change_pct']}%)" for d in decaying[:10]] + [""]
    if res["striking_distance"]:
        lines += ["## Opportunities: page 2, one push from page 1", ""] + [
            f"- {s['query']} — position {s['position']}, {s['impressions']} impressions" for s in res["striking_distance"][:12]]
        if saved:
            lines.append(f"\n{saved} new keyword(s) were added to the keyword backlog, so upcoming articles target them.")
        lines.append("")
    if res["low_ctr"]:
        lines += ["## Ranking but ignored: rewrite title and meta description", ""] + [
            f"- {c['query']} — position {c['position']}, CTR {c['ctr']}% on {c['impressions']} impressions" for c in res["low_ctr"][:8]] + [""]
    return "\n".join(lines).strip()


async def run(ctx, cfg: dict[str, Any], items: list[FlowItem]) -> list[FlowItem]:
    conn_ids = cfg.get("connection") or []
    if not conn_ids:
        raise ValueError("Pick a 'Google Search Console' connection: the Rank Tracker needs real search data")
    days = max(7, min(int(cfg.get("days", 28)), 90))
    min_imp = max(1, int(cfg.get("min_impressions", 20)))
    end = utcnow().date() - timedelta(days=LAG_DAYS)
    start = end - timedelta(days=days - 1)
    p_end, p_start = start - timedelta(days=1), start - timedelta(days=days)

    async def fetch_rows(a, b):
        return await invoke(ctx, "seo.gsc", summary=lambda r: {"rows": len(r)}, connection_id=conn_ids[0], start=a.isoformat(), end=b.isoformat(),
                            dimensions=["query", "page"], row_limit=5000)

    rows_now, rows_before = await fetch_rows(start, end), await fetch_rows(p_start, p_end)
    if not rows_now:
        await ctx.log("Search Console returned no data for this period (new site, or the property has no impressions yet)", "warn")
        return []
    q_now, q_before = aggregate(rows_now, 0), aggregate(rows_before, 0)
    p_now, p_before = aggregate(rows_now, 1), aggregate(rows_before, 1)
    t_now, t_before = totals(q_now), totals(q_before)
    res = analyse(q_now, q_before, min_impressions=min_imp, brand=list(cfg.get("brand_terms") or []))
    decaying = decaying_pages(p_now, p_before)

    saved = 0
    if cfg.get("dataset") and cfg.get("add_opportunities", True) and res["striking_distance"]:
        ds = await load_dataset(ctx, cfg["dataset"])
        records = []
        for s in res["striking_distance"][: int(cfg.get("max_new_keywords", 15))]:
            intent, _ = intent_of(s["query"])
            records.append(({"keyword": s["query"], "intent": intent, "status": "new", "seed": "search console", "source": "gsc",
                             "words": len(s["query"].split()), "question": s["query"].split()[0].lower() in ("how", "what", "why", "when", "where", "can", "does", "is")}, None))
        counts = await invoke(ctx, "dataset.upsert", summary=lambda c: dict(c), dataset_id=str(ds.id), records=records, update_existing=False)
        saved = int(counts.get("created", 0)) if ctx.persist else 0
        await ctx.log(f"Opportunities: {counts.get('created', 0)} new keyword(s) for the backlog, {counts.get('skipped', 0) + counts.get('updated', 0)} already there")

    site = ctx.workspace_domain or "this site"
    report = report_markdown(site, days, t_now, t_before, res, decaying, saved)
    ctx.outputs["report"] = report
    bad = len(res["losers"]) + len(decaying)
    await ctx.log(f"{int(t_now['clicks'])} clicks, {int(t_now['impressions'])} impressions; {len(res['winners'])} winners, {len(res['losers'])} losers, "
                  f"{len(res['striking_distance'])} opportunities, {len(decaying)} decaying page(s)")
    summary = (f"{int(t_now['clicks'])} clicks ({_pct(t_now['clicks'], t_before['clicks']) or 0:+}%), position {t_now['position']:.1f}; "
               f"{len(res['winners'])} up, {bad} down, {len(res['striking_distance'])} opportunities")
    return [FlowItem(title=f"Search performance: {int(t_now['clicks'])} clicks, {bad} issue(s)", text=report, summary=summary, formats={"article": report},
                     data={"totals": {"now": t_now, "before": t_before}, **res, "decaying_pages": decaying, "keywords_added": saved})]
