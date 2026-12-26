"""Site Crawler & Auditor (@self step): audits every page the team fetched (sitemap_read → page_fetch).

On-page basics come from the platform's analyze_page (title, meta, H1, canonical, Open Graph, JSON-LD, thin content);
aentazo.seo.audit adds indexability, hreflang, image alt coverage, duplicate content fingerprints and broken internal
links. Every finding has the page URL and its evidence. One record per page is upserted into the audit dataset."""

from __future__ import annotations

from typing import Any

from aentazo.harness.context import AgentCall
from aentazo.seo import audit, guide, linking, pagecheck
from aentazo.core.db import utcnow
from aentazo.platform.flow import FlowItem
from aentazo.platform.kinds.site_auditor import analyze_page


def _status(call: AgentCall, it: FlowItem, url: str) -> int | None:
    status = (call.scratch.get("status") or {}).get(url)
    if status is None:
        status = it.data.get("http_status")
    try:
        return int(status) if status is not None else None
    except (TypeError, ValueError):
        return None


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    html_by_url: dict[str, str] = dict(call.scratch.get("html") or {})
    pages: list[dict[str, Any]] = []
    by_url: dict[str, FlowItem] = {}
    for it in items:
        url = it.url or it.data.get("url")
        if not url or url in by_url or it.data.get("passthrough"):
            continue  # pass-through input items (sitemap_read) are not pages of the crawl
        by_url[url] = it
        status = _status(call, it, url)
        html = html_by_url.get(url)
        if html is None and it.data.get("final_url"):
            html = html_by_url.get(it.data["final_url"])
        base = analyze_page(html, url, status or 200) if html is not None and status is not None and status < 400 else None
        pages.append(audit.page_findings(url, status, html if status is not None and status < 400 else None, base,
                                         it.data.get("fetch_error")))
    if not pages:
        raise ValueError("No pages to audit: check the site URL (site_url) and that its sitemap or home page can be read")
    audit.cross_page_findings(pages, html_by_url, {p["url"]: p["status"] for p in pages})
    extra = audit.site_findings(pages)
    plat = extra["platform"]
    matrix, link_actions = _indexability_and_links(call, pages, by_url, html_by_url)
    extra.update(indexability=matrix, link_action_plan=link_actions,
                 tracking_ids=sorted({i for p in pages for i in ((p.get("tracking") or {}).get("ga4_ids") or []) + ((p.get("tracking") or {}).get("gtm_ids") or [])}))
    row_by_url = {r["url"]: r for r in matrix}
    out: list[FlowItem] = []
    today = utcnow().date().isoformat()
    records = []
    for p in pages:
        audit.finalize(p, plat)
        it = by_url[p["url"]]
        it.title = p.get("title") or it.title or p["url"]
        it.data.update({"url": p["url"], "status": p["status"], "title": p.get("title"), "indexable": bool(p["indexable"]),
                        "issues": p["issues"], "severity": p["severity"], "findings": p["findings"], "words": int(p.get("words") or 0),
                        "alt_coverage": p.get("alt_coverage"), "fingerprint": p.get("fingerprint"), "hreflang": p.get("hreflang") or [],
                        "platform": p.get("platform"), "indexability": row_by_url.get(p["url"]), "forms": p.get("forms") or [],
                        "tracking": {k: v for k, v in (p.get("tracking") or {}).items() if k in ("ga4_ids", "gtm_ids", "ua_ids", "lead_events")},
                        "cro": p.get("cro")})
        out.append(it)
        records.append(({"url": p["url"], "status": p["status"], "title": p.get("title"), "indexable": bool(p["indexable"]),
                         "issues": p["issues"], "severity": p["severity"], "words": int(p.get("words") or 0),
                         "alt_coverage": p.get("alt_coverage"), "fingerprint": p.get("fingerprint"), "audited_at": today}, p["url"]))
    ds = call.setting("audit_dataset", "")
    if ds:
        res = await call.tool("dataset.upsert", summary=lambda r: dict(r), dataset_id=ds, records=records)
        await call.log(f"Audit dataset: {res.get('created', 0)} new, {res.get('updated', 0)} updated page record(s)")
    else:
        call.notes.append("No audit dataset configured: findings are on this run only")
    site = call.site_url() or audit.site_of(pages[0]["url"])
    report = audit.report_markdown(site, pages, extra)
    call.output("report", report)
    counts = {s: sum(1 for p in pages if p["severity"] == s) for s in ("critical", "major", "minor")}
    call.shared["audit"] = {"pages": len(pages), **counts, "platform": plat}
    call.shared["indexability"] = {"pages": len(matrix), "not_indexable": sum(1 for r in matrix if r["verdict"] != "indexable")}
    call.shared["link_action_plan"] = link_actions
    call.shared["lead_forms"] = {"forms": len(extra["forms"]), "test_cases": len(extra["test_matrix"])}
    await call.log(f"Audited {len(pages)} page(s): {counts['critical']} critical, {counts['major']} major, {counts['minor']} minor")
    out.sort(key=lambda i: (audit.SEVERITY_ORDER.get(i.data["severity"], 9), i.data["url"]))
    return out


def _indexability_and_links(call: AgentCall, pages: list[dict[str, Any]], by_url: dict[str, FlowItem], html_by_url: dict[str, str]):
    """The indexability matrix (adds redirected / blocked / not-in-sitemap / orphan findings) and the internal-link action plan."""
    graph = linking.build_graph({u: h for u, h in html_by_url.items() if h})
    counts = linking.inbound(graph)
    listed = call.scratch.get("sitemap_total") or call.shared.get("sitemap_total")
    crawled = sum(1 for p in pages if p.get("status") and p["status"] < 400)
    sitemap_used = bool(call.shared.get("sitemaps"))
    matrix, targets = [], []
    for p in pages:
        it = by_url[p["url"]]
        via = it.data.get("discovered_via")
        in_sitemap = (via == "sitemap") if (via and sitemap_used) else None
        inbound = counts.get(linking.canon(p["url"])) if graph else None
        home = linking.is_home(p["url"])
        conf = linking.orphan_confidence(p["url"], crawled=crawled, listed=listed) if inbound == 0 and not home else None
        status = p.get("status")
        row = pagecheck.indexability_row(p["url"], status=status, final_url=it.data.get("final_url"), html=html_by_url.get(p["url"]) if status and status < 400 else None,
                                         blocked_by_robots=bool(it.data.get("blocked_by_robots")), in_sitemap=in_sitemap, inbound=inbound if not home else None, orphan_confidence=conf)
        matrix.append(row)
        v = row["verdict"]
        if v == "blocked_by_robots":
            p["findings"].append({"check": "blocked_by_robots", "severity": "major", "evidence": "; ".join(row["reasons"])})
        elif v == "redirected":
            p["findings"].append({"check": "redirected", "severity": "minor", "evidence": "; ".join(row["reasons"])})
        elif v == "indexable" and in_sitemap is False:
            p["findings"].append({"check": "not_in_sitemap", "severity": "minor", "evidence": "indexable page that is not listed in the sitemap"})
        if conf and v == "indexable":
            p["findings"].append({"check": "orphan", "severity": "minor", "evidence": f"0 internal links point here ({conf})"})
            targets.append({"url": p["url"], "title": p.get("title") or p["url"]})
    actions = linking.action_plan(graph, targets=targets, inbound_counts=counts, crawled=crawled, listed=listed) if targets else []
    return matrix, actions
