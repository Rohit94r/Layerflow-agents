"""Backlink Monitor (@self step): who links to the site, what changed, what looks risky and who to ask for a link next.

Reads, through the `backlinks.fetch` tool (DataForSEO, the client's own account), the site's live and lost referring domains
and the referring domains of up to five competitors. Everything after that is counting and thresholds, no model:

  new       first seen within `new_days`
  lost      the domain's last link disappeared (DataForSEO `lost_date`)
  risky     average spam score of the domain's links >= `toxic_spam_score` (review first: Google ignores most bad links)
  target    links to >= `min_competitors` competitors, not to the site, not risky, domain rank >= `min_domain_rank`

Rows go to the backlinks and link-targets datasets (Excel / CSV / PDF export from the dataset page). A `max_spend_usd` cap
stops further paid calls. Not connected: says so and does nothing."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from aentazo.core.db import utcnow
from aentazo.harness.context import AgentCall
from aentazo.platform.dataforseo import bare_domain
from aentazo.platform.flow import FlowItem


def seen_on(value: Any) -> datetime | None:
    """DataForSEO dates look like '2019-11-15 12:57:46 +00:00'."""
    try:
        return datetime.strptime(str(value)[:10], "%Y-%m-%d").replace(tzinfo=UTC)
    except (TypeError, ValueError):
        return None


def classify(item: dict[str, Any], *, now: datetime, new_days: int, toxic: int) -> str:
    if item.get("lost_date"):
        return "lost"
    if int(item.get("spam_score") or 0) >= toxic:
        return "risky"
    first = seen_on(item.get("first_seen"))
    if first and now - first <= timedelta(days=new_days):
        return "new"
    return "healthy"


def find_targets(ours: set[str], rivals: dict[str, list[dict[str, Any]]], *, toxic: int, min_rank: int, min_competitors: int) -> list[dict[str, Any]]:
    """Domains that link to at least `min_competitors` of the competitors but not to us."""
    by_domain: dict[str, dict[str, Any]] = {}
    for rival, items in rivals.items():
        for it in items:
            d = it["domain"]
            if d in ours or it.get("lost_date") or int(it.get("spam_score") or 0) >= toxic or int(it.get("rank") or 0) < min_rank:
                continue
            row = by_domain.setdefault(d, {"domain": d, "rank": 0, "competitors": [], "backlinks": 0, "spam_score": 0})
            row["rank"] = max(row["rank"], int(it.get("rank") or 0))
            row["backlinks"] += int(it.get("backlinks") or 0)
            row["spam_score"] = max(row["spam_score"], int(it.get("spam_score") or 0))
            if rival not in row["competitors"]:
                row["competitors"].append(rival)
    out = []
    for row in by_domain.values():
        if len(row["competitors"]) < min_competitors:
            continue
        row["priority"] = max(0, min(100, row["rank"] + 15 * (len(row["competitors"]) - 1)))
        out.append(row)
    out.sort(key=lambda r: (-r["priority"], r["domain"]))
    return out


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    target = bare_domain(str(call.setting("target_domain", "") or call.site_url()))
    if not target:
        call.notes.append("No website set: add your domain in the Backlink Monitor settings")
        await call.log("No target domain", "warn")
        return []
    rivals = []
    for r in call.setting("competitor_domains", []) or []:
        d = bare_domain(str(r))
        if d and d != target and d not in rivals:
            rivals.append(d)
    rivals = rivals[:5]
    max_domains = max(50, min(1000, int(call.setting("max_domains", 500))))
    new_days = int(call.setting("new_days", 30))
    toxic = int(call.setting("toxic_spam_score", 60))
    min_rank = int(call.setting("min_domain_rank", 15))
    min_comp = 1 if len(rivals) <= 1 else max(1, min(len(rivals), int(call.setting("min_competitors", 2))))
    cap = float(call.setting("max_spend_usd", 1))
    spent = 0.0
    now = utcnow().replace(tzinfo=UTC)

    async def fetch(domain: str, status: str, limit: int) -> dict[str, Any]:
        nonlocal spent
        res = await call.tool("backlinks.fetch", summary=lambda r: {"connected": r["connected"], "domains": len(r["items"]), "cost": r["cost"]},
                              target=domain, kind="domains", limit=limit, status=status)
        spent += float(res.get("cost") or 0.0)
        return res

    live = await fetch(target, "live", max_domains)
    if not live["connected"]:
        call.notes.append("Add DataForSEO in Connections so the Backlink Monitor can read your backlinks")
        await call.log("DataForSEO is not connected; nothing to check", "warn")
        call.shared["backlinks"] = {"connected": False}
        return []
    lost = await fetch(target, "lost", 200) if spent < cap else {"items": []}

    rows: dict[str, dict[str, Any]] = {}
    for it in live["items"]:
        rows[it["domain"]] = {**it, "status": classify(it, now=now, new_days=new_days, toxic=toxic)}
    for it in lost["items"]:
        if it["domain"] not in rows:
            rows[it["domain"]] = {**it, "status": "lost"}

    rival_items: dict[str, list[dict[str, Any]]] = {}
    skipped: list[str] = []
    for rival in rivals:
        if spent >= cap:
            skipped.append(rival)
            continue
        rival_items[rival] = (await fetch(rival, "live", max_domains))["items"]
    if skipped:
        call.notes.append(f"Spending cap ${cap:g} reached: {', '.join(skipped)} was not read. Raise 'Stop after spending' to include it")
    targets = find_targets(set(rows), rival_items, toxic=toxic, min_rank=min_rank, min_competitors=min_comp)[: int(call.setting("max_opportunities", 50))]

    counts = {s: sum(1 for r in rows.values() if r["status"] == s) for s in ("healthy", "new", "risky", "lost")}
    stamp = now.date().isoformat()
    ds = str(call.setting("backlinks_dataset", "") or "")
    opp_ds = str(call.setting("opportunities_dataset", "") or "")
    if ds and rows:
        recs = [({"domain": r["domain"], "status": r["status"], "rank": r["rank"], "backlinks": r["backlinks"], "referring_pages": r["referring_pages"],
                  "spam_score": r["spam_score"], "first_seen": str(r.get("first_seen") or "")[:10], "lost_date": str(r.get("lost_date") or "")[:10],
                  "checked_at": stamp}, f"https://{r['domain']}") for r in rows.values()]
        await call.tool("dataset.upsert", summary=lambda r: dict(r), dataset_id=ds, records=recs)
    elif rows:
        call.notes.append("No backlinks dataset configured: the results are on this run only")
    if opp_ds and targets:
        recs = [({"domain": t["domain"], "priority": t["priority"], "rank": t["rank"], "competitors": t["competitors"],
                  "competitor_count": len(t["competitors"]), "backlinks_to_competitors": t["backlinks"],
                  "action": f"Ask for a link: it links to {len(t['competitors'])} competitor(s) ({', '.join(t['competitors'])}) but not to you",
                  "found_at": stamp}, f"https://{t['domain']}") for t in targets]
        await call.tool("dataset.upsert", summary=lambda r: dict(r), dataset_id=opp_ds, records=recs)
    elif targets:
        call.notes.append("No link-targets dataset configured: the targets are on this run only")

    summary = {"kind": "summary", "domain": target, "backlinks": int(live["total"]), "competitors": rivals, **{k: v for k, v in counts.items()}}
    out = [FlowItem(title=f"Backlinks of {target}: {live['total']} referring domain(s)", data=summary)]
    for status, kind in (("risky", "risky"), ("lost", "lost"), ("new", "new")):
        for r in sorted((r for r in rows.values() if r["status"] == status), key=lambda r: -r["rank"])[:25]:
            action = {"risky": "Review this link. Only disavow it if it is clearly paid or spammy; Google ignores most bad links",
                      "lost": "A link disappeared. If the page still matters, ask the site owner to restore it",
                      "new": "A new link. Check it is relevant and say thanks"}[kind]
            out.append(FlowItem(title=r["domain"], url=f"https://{r['domain']}", data={"kind": kind, "domain": r["domain"], "rank": r["rank"],
                                                                                          "spam_score": r["spam_score"], "backlinks": r["backlinks"], "action": action}))
    for t in targets:
        out.append(FlowItem(title=t["domain"], url=f"https://{t['domain']}",
                            data={"kind": "opportunity", "domain": t["domain"], "rank": t["rank"], "spam_score": t["spam_score"], "backlinks": t["backlinks"],
                                  "competitors": t["competitors"], "priority": t["priority"],
                                  "action": f"Ask for a link: it links to {len(t['competitors'])} competitor(s) but not to you"}))

    lines = [f"# Backlink report for {target}", "",
             f"{live['total']} referring domain(s) in DataForSEO's index. This run read {len(rows)}: {counts['healthy'] + counts['new']} active "
             f"({counts['new']} new in the last {new_days} days), {counts['risky']} risky, {counts['lost']} lost.", ""]
    if rivals:
        lines += [f"Competitors compared: {', '.join(rivals)}. {len(targets)} link-building target(s) found "
                  f"(sites linking to {min_comp}+ of them, not to you).", ""]
    else:
        lines += ["Add competitor domains in the settings to find sites that link to them but not to you.", ""]
    for title, status in (("Risky domains", "risky"), ("Lost domains", "lost"), ("New domains", "new")):
        chosen = sorted((r for r in rows.values() if r["status"] == status), key=lambda r: -r["rank"])[:10]
        if chosen:
            lines += [f"## {title}", ""] + [f"- {r['domain']} (rank {r['rank']}, spam score {r['spam_score']})" for r in chosen] + [""]
    if targets:
        lines += ["## Link-building targets", ""] + [f"- {t['domain']} (rank {t['rank']}): links to {', '.join(t['competitors'])}" for t in targets[:15]] + [""]
    lines.append(f"Spent on DataForSEO this run: about ${spent:.3f}. Data and scores are DataForSEO's; they do not predict rankings.")
    call.output("report", "\n".join(lines).strip())
    call.shared["backlinks"] = {"connected": True, "domain": target, "total": int(live["total"]), "targets": len(targets), "spent_usd": round(spent, 4), **counts}
    await call.log(f"{target}: {len(rows)} domain(s) read, {counts['new']} new, {counts['lost']} lost, {counts['risky']} risky, {len(targets)} target(s), ~${spent:.3f}")
    return out
