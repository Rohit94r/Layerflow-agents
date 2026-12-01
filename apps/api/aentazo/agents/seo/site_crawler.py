"""Site Crawler & Auditor (@self step): audits every page the team fetched (sitemap_read → page_fetch).

On-page basics come from the platform's analyze_page (title, meta, H1, canonical, Open Graph, JSON-LD, thin content);
aentazo.seo.audit adds indexability, hreflang, image alt coverage, duplicate content fingerprints and broken internal
links. Every finding has the page URL and its evidence. One record per page is upserted into the audit dataset."""

from __future__ import annotations

from typing import Any

from aentazo.harness.context import AgentCall
from aentazo.seo import audit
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
    out: list[FlowItem] = []
    today = utcnow().date().isoformat()
    records = []
    for p in pages:
        audit.finalize(p)
        it = by_url[p["url"]]
        it.title = p.get("title") or it.title or p["url"]
        it.data.update({"url": p["url"], "status": p["status"], "title": p.get("title"), "indexable": bool(p["indexable"]),
                        "issues": p["issues"], "severity": p["severity"], "findings": p["findings"], "words": int(p.get("words") or 0),
                        "alt_coverage": p.get("alt_coverage"), "fingerprint": p.get("fingerprint"), "hreflang": p.get("hreflang") or []})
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
    report = audit.report_markdown(site, pages)
    call.output("report", report)
    counts = {s: sum(1 for p in pages if p["severity"] == s) for s in ("critical", "major", "minor")}
    call.shared["audit"] = {"pages": len(pages), **counts}
    await call.log(f"Audited {len(pages)} page(s): {counts['critical']} critical, {counts['major']} major, {counts['minor']} minor")
    out.sort(key=lambda i: (audit.SEVERITY_ORDER.get(i.data["severity"], 9), i.data["url"]))
    return out
