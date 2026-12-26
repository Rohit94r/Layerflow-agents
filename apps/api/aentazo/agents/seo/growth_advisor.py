"""SEO Growth Advisor (@self step): prioritised recommendations computed from the workspace's REAL records only —
the site audit, keyword map, page plan, live verification checks, content and (optionally) a Search Console export.
Every recommendation cites the records it is based on; one without evidence is never emitted. No metric is
invented and nothing promises rankings: the advisor talks about coverage, freshness, fixes and measurements."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from aentazo.harness.context import AgentCall
from aentazo.seo.audit import ALL_CHECKS
from aentazo.seo.guide import GUIDE, OUTCOME
from aentazo.seo.cities import display_name
from aentazo.platform.flow import FlowItem

SEVERITY_PRIORITY = {"critical": 90, "major": 70, "minor": 40}


def rec(title: str, why: str, priority: int, impact: str, effort: str, evidence: list[dict[str, Any]], kind: str) -> dict[str, Any]:
    return {"recommendation": title, "why": why, "priority": max(0, min(100, int(priority))), "impact": impact, "effort": effort,
            "evidence": evidence, "kind": kind}


STANDARD = {
    "audit": ("Read from the latest crawl of your pages as delivered (HTML); JavaScript-added content is not seen.", "Run the Full SEO run again: the crawl re-audits these pages and the finding should be gone."),
    "live": ("The live page was fetched once; a CDN cache can show an older copy.", "The Publisher & Verifier re-fetches the live page on the next run: every check should pass."),
    "data": ("Only your own dataset rows count; nothing is looked up elsewhere.", "Re-run the keyword map: the held-back pages should move to 'ready'."),
    "coverage": ("A page counts as covered only when published content or a passing live check exists.", "After publishing, the verifier's live check for the URL passes."),
    "content": ("Drafts waiting are counted from the content list.", "The draft count in the SEO Room drops to zero."),
    "measurement": ("Search Console rows are the export you provided, not live data.", "Re-import a fresh Search Console export in 2–4 weeks and compare the same queries."),
}


def standardize(r: dict[str, Any]) -> dict[str, Any]:
    """The same fields on every recommendation as on every audit finding: evidence, assumption, fix, where, priority, how to verify."""
    assumption, verify = STANDARD.get(r["kind"], STANDARD["audit"])
    if r["kind"] == "audit" and r.get("check") in GUIDE:
        assumption, verify = GUIDE[r["check"]]
    r.setdefault("assumption", assumption)
    r.setdefault("fix", r["recommendation"])
    r.setdefault("where", "Where each page is edited; the audit report names the exact place for your platform.")
    r.setdefault("how_to_verify", verify)
    r.setdefault("outcome", OUTCOME)
    r["priority_label"] = "P1" if r["priority"] >= 80 else "P2" if r["priority"] >= 55 else "P3"
    return r


def ev(record: str, field: str, value: Any) -> dict[str, Any]:
    return {"record": record, "field": field, "value": value if isinstance(value, int | float | bool) or value is None else str(value)[:300]}


async def _query(call: AgentCall, key: str) -> list[dict[str, Any]]:
    ds = call.setting(key, "")
    if not ds:
        return []
    return await call.tool("dataset.query", summary=lambda r: {"records": len(r)}, dataset_id=ds, limit=5000)


def audit_recs(audit: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_check: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in audit:
        for check in r.get("issues") or []:
            by_check[check].append(r)
    out = []
    for check, rows in by_check.items():
        title, sev, why, fix = ALL_CHECKS.get(check, (check, "minor", "", "Review these pages"))
        prio = SEVERITY_PRIORITY.get(sev, 40) + min(10, len(rows))
        out.append(rec(f"{fix} ({title.lower()}, {len(rows)} page(s))", f"{why}. Found by the latest site audit.", prio,
                       "high" if sev == "critical" else "medium" if sev == "major" else "low", "low" if len(rows) <= 3 else "medium",
                       [ev(f"seo-audit:{r.get('url') or r.get('key')}", "issues", check) for r in rows[:10]], "audit") | {"check": check})
    return out


def data_recs(plan: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_city: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for p in plan:
        if p.get("needs_data") and p.get("city"):
            by_city[str(p["city"])].append(p)
    out = []
    for city, rows in by_city.items():
        missing = sorted({f for r in rows for f in r.get("missing_fields") or []})
        out.append(rec(f"Add {', '.join(missing) or 'local data'} for {display_name(city)} to unlock {len(rows)} page(s)",
                       "These pages are held back until your dataset has enough real local facts (no thin doorway pages).",
                       55 + min(25, 5 * len(rows)), "medium", "medium",
                       [ev(f"seo-page-plan:{r.get('cluster_id') or r.get('key')}", "missing_fields", ", ".join(r.get("missing_fields") or []))
                        for r in rows[:10]], "data"))
    return out


def publish_recs(plan: list[dict[str, Any]], content: list[dict[str, Any]], checks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    live = {str(c.get("url") or c.get("key") or "").rstrip("/") for c in checks if c.get("passed")}
    covered = {str((c.get("seo") or {}).get("canonical_url") or "").rstrip("/") for c in content if c.get("status") in ("published", "approved")}
    out = []
    for p in plan:
        url = str(p.get("target_url") or "").rstrip("/")
        if p.get("needs_data") or not url or url in live or url in covered:
            continue
        out.append(rec(f"Publish the page for '{p.get('primary_keyword')}'", "It is planned with enough local data but no published "
                       "content or verified live page covers it yet.", int(0.8 * float(p.get("priority") or 50)), "medium", "medium",
                       [ev(f"seo-page-plan:{p.get('cluster_id') or p.get('key')}", "target_url", p.get("target_url"))], "coverage"))
    return out


def live_recs(checks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for c in checks:
        if c.get("passed") is False:
            mism = c.get("mismatches") or []
            out.append(rec(f"Fix the live page {c.get('url') or c.get('key')}", "The live page does not match what was approved: "
                           + (", ".join(map(str, mism[:4])) or f"HTTP {c.get('http_status')}"), 85, "high", "low",
                           [ev(f"seo-live-checks:{c.get('url') or c.get('key')}", "mismatches", ", ".join(map(str, mism)) or c.get("http_status"))],
                           "live"))
    return out


def content_recs(content: list[dict[str, Any]]) -> list[dict[str, Any]]:
    drafts = [c for c in content if c.get("status") == "draft"]
    if not drafts:
        return []
    return [rec(f"Review {len(drafts)} draft(s) waiting for approval", "Drafts are not published until someone approves them.",
                55, "medium", "low", [ev(f"content:{c['id']}", "status", "draft") for c in drafts[:10]], "content")]


def gsc_recs(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    zero = [r for r in rows if r.get("page") and int(r.get("impressions") or 0) == 0]
    if zero:
        out.append(rec(f"{len(zero)} page(s) had no impressions in the Search Console export",
                       "Check they are indexable, internally linked and match a real search need.", 50, "medium", "medium",
                       [ev(f"gsc:{r['page']}", "impressions", 0) for r in zero[:10]], "measurement"))
    by_query: dict[str, set[str]] = defaultdict(set)
    for r in rows:
        if r.get("query") and r.get("page") and int(r.get("impressions") or 0) > 0:
            by_query[str(r["query"])].add(str(r["page"]))
    for q, pages in by_query.items():
        if len(pages) > 1:
            out.append(rec(f"Several pages compete for '{q}'", "More than one of your pages shows for the same query (cannibalisation); "
                           "make one the main page and link the others to it.", 65, "medium", "medium",
                           [ev(f"gsc:{p}", "query", q) for p in sorted(pages)[:10]], "measurement"))
    return out


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    audit = await _query(call, "audit_dataset")
    kmap = await _query(call, "keyword_map_dataset")
    plan = await _query(call, "page_plan_dataset")
    checks = await _query(call, "live_checks_dataset")
    content = await call.tool("content.list", summary=lambda r: {"items": len(r)}, limit=1000)
    gsc: list[dict[str, Any]] = []
    csv_text = str(call.setting("gsc_csv", "") or "")
    if csv_text.strip():
        gsc = await call.tool("gsc.import", summary=lambda r: {"rows": len(r)}, csv_text=csv_text)

    recs = [*live_recs(checks), *audit_recs(audit), *data_recs(plan), *publish_recs(plan, content or [], checks),
            *content_recs(content or []), *gsc_recs(gsc)]
    recs = [standardize(r) for r in recs if r["evidence"]]
    recs.sort(key=lambda r: (-r["priority"], r["recommendation"]))
    recs = recs[: int(call.setting("max_recommendations", 20))]

    planned = [p for p in plan if not p.get("needs_data")]
    lines = ["# SEO growth report", "",
             f"Records used: {len(audit)} audited page(s), {len(kmap)} keyword(s), {len(plan)} planned page(s) "
             f"({len(planned)} with enough local data), {len(checks)} live check(s), {len(content or [])} content item(s)"
             + (f", {len(gsc)} Search Console row(s)" if gsc else "") + ".", ""]
    if not recs:
        lines.append("No recommendation: there is not enough data yet. Run the site audit and the keyword map first.")
    for i, r in enumerate(recs, 1):
        lines += [f"## {i}. {r['recommendation']} ({r['priority_label']}, score {r['priority']})", "", r["why"], "",
                  "- **Evidence:** " + "; ".join(f"{e['record']} {e['field']}={e['value']}" for e in r["evidence"][:5]),
                  f"- **Assumption:** {r['assumption']}", f"- **Fix:** {r['fix']}", f"- **Where to apply:** {r['where']}",
                  f"- **How to verify:** {r['how_to_verify']}", f"- **Outcome:** {r['outcome']}", ""]
    lines.append("This report measures coverage, fixes and freshness from your own records. It does not predict rankings.")
    call.output("report", "\n".join(lines).strip())
    call.shared["advisor"] = {"recommendations": len(recs), "audit_pages": len(audit), "keywords": len(kmap), "planned": len(planned)}
    await call.log(f"{len(recs)} recommendation(s) from {len(audit) + len(kmap) + len(plan) + len(checks)} record(s)")
    return [FlowItem(title=r["recommendation"], text=r["why"], data=r) for r in recs]
