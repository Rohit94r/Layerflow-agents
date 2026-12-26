"""On-demand SEO tools that need no run: a quick audit of one URL, a redirect migration plan (optionally checked against
the live site), and the ingest of a PageSpeed / Lighthouse report. All deterministic; every fetch goes through the SSRF-safe
fetcher and respects robots.txt."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from aentazo.core.deps import Principal, require
from aentazo.core.errors import ApiError
from aentazo.platform.kinds.site_auditor import analyze_page
from aentazo.platform.net import new_fetcher
from aentazo.seo import audit, guide, pagecheck, redirects
from aentazo.services.canonical import canonicalize
from aentazo.services.fetcher import FetchError

router = APIRouter(tags=["seo-tools"])


def _url(u: str) -> str:
    u = u.strip()
    if not u.startswith(("http://", "https://")):
        u = "https://" + u
    if "." not in (u.split("//", 1)[1].split("/", 1)[0]):
        raise ApiError(422, "invalid_url", "Enter a full web address, e.g. https://www.example.com/page")
    return u


class QuickAuditBody(BaseModel):
    model_config = ConfigDict(extra="ignore")
    url: str = Field(min_length=4, max_length=500)


@router.post("/seo/quick-audit")
async def quick_audit(body: QuickAuditBody, principal: Principal = Depends(require("agents.run"))) -> dict[str, Any]:
    """Audit ONE page now: on-page basics, indexability row, platform-specific fix locations, forms, tracking, performance hints and
    CRO structure. Reads only that page (no crawl), so internal-link, duplicate and broken-link checks are not part of it."""
    url = _url(body.url)
    async with new_fetcher() as fetcher:
        try:
            res = await fetcher.get(url, respect_robots=True, use_cache=False)
        except FetchError as exc:
            if getattr(exc, "kind", None) == "robots":
                row = pagecheck.indexability_row(url, status=None, final_url=None, html=None, blocked_by_robots=True, in_sitemap=None, inbound=None)
                return {"ok": False, "url": url, "error": "robots.txt disallows this page for crawlers", "indexability": row, "findings": []}
            code = getattr(exc, "status", None)
            if isinstance(code, int) and code >= 400:  # an error status IS the audit result for this page
                page = audit.page_findings(url, code, None, None, None)
                audit.finalize(page, "generic")
                row = pagecheck.indexability_row(url, status=code, final_url=url, html=None, blocked_by_robots=False, in_sitemap=None, inbound=None)
                return {"ok": True, "url": url, "final_url": url, "status": code, "platform": "generic", "severity": page["severity"], "findings": page["findings"],
                        "indexability": row, "forms": [], "test_matrix": [], "tracking": {}, "cro": None, "report": audit.report_markdown(audit.site_of(url), [page], {"indexability": [row]}),
                        "not_checked": ["everything inside the page: it did not load"]}
            return {"ok": False, "url": url, "error": str(exc)[:300], "findings": []}
    status = res.status
    html = res.text if status < 400 else None
    base = analyze_page(html, url, status) if html is not None else None
    page = audit.page_findings(url, status, html, base, None)
    plat = page.get("platform") or "generic"
    site = audit.site_findings([page]) if html else {"platform": "generic", "platform_name": guide.PLATFORM_NAMES["generic"], "event_spec": pagecheck.event_spec(), "forms": [], "test_matrix": []}
    row = pagecheck.indexability_row(url, status=status, final_url=res.final_url, html=html, blocked_by_robots=False, in_sitemap=None, inbound=None)
    if row["verdict"] == "redirected":
        page["findings"].append({"check": "redirected", "severity": "minor", "evidence": "; ".join(row["reasons"])})
    audit.finalize(page, plat)
    extra = {**site, "indexability": [row], "tracking_ids": sorted((page.get("tracking") or {}).get("ga4_ids", []) + (page.get("tracking") or {}).get("gtm_ids", []))}
    return {"ok": True, "url": url, "final_url": res.final_url, "status": status, "platform": site["platform"], "severity": page["severity"],
            "findings": page["findings"], "indexability": row, "forms": page.get("forms") or [], "test_matrix": page.get("test_matrix") or [],
            "tracking": {k: v for k, v in (page.get("tracking") or {}).items() if k != "findings"}, "cro": page.get("cro"),
            "report": audit.report_markdown(audit.site_of(url), [page], extra),
            "not_checked": ["internal links to this page", "duplicate content across the site", "X-Robots-Tag header", "pages behind JavaScript rendering"]}


class RedirectPlanBody(BaseModel):
    model_config = ConfigDict(extra="ignore")
    old_urls: list[str] = Field(min_length=1, max_length=500)
    new_urls: list[str] = Field(min_length=1, max_length=1000)
    platform: str = Field(default="generic", max_length=20)
    check_live: bool = False


@router.post("/seo/redirect-plan")
async def redirect_plan(body: RedirectPlanBody, principal: Principal = Depends(require("agents.run"))) -> dict[str, Any]:
    """Map old URLs to new ones (301, page to page) with a confidence label, ready-to-paste rules for the platform, and, with
    check_live, what each old URL does on the live site right now (first 40): the loops, chains and wrong targets to fix."""
    plan = redirects.plan_redirects([_url(u) for u in body.old_urls], [_url(u) for u in body.new_urls])
    platform = body.platform if body.platform in guide.PLATFORM_NAMES else "generic"
    out: dict[str, Any] = {**plan, "platform": platform, "rules_text": redirects.rules_for(platform, plan)}
    if body.check_live:
        live, mismatches = [], []
        async with new_fetcher() as fetcher:
            for row in plan["map"][:40]:
                try:
                    r = await fetcher.probe(row["from"], respect_robots=True, max_redirects=5)
                except FetchError as exc:
                    live.append({"from": row["from"], "error": str(exc)[:120]})
                    continue
                final = r.get("final_url") or row["from"]
                ok = canonicalize(str(final)) == canonicalize(row["to"]) and int(r.get("status") or 0) < 400
                live.append({"from": row["from"], "final_url": final, "status": r.get("status"), "matches_plan": ok})
                if not ok:
                    mismatches.append(f"{row['from']} ends at {final} (HTTP {r.get('status')}), plan says {row['to']}")
        out["live"] = live
        out["live_mismatches"] = mismatches
        out["live_note"] = "Only the first 40 mapped URLs were checked. Run again after the redirects are in place: every row should show matches_plan true."
    return out


class PerfReportBody(BaseModel):
    model_config = ConfigDict(extra="ignore")
    report: dict[str, Any]


@router.post("/seo/perf-report")
async def perf_report(body: PerfReportBody, principal: Principal = Depends(require("agents.run"))) -> dict[str, Any]:
    """Read a PageSpeed Insights API response or Lighthouse JSON you provide: field vs lab kept apart, the evidence source named,
    a short prioritised fix list and a re-test checklist."""
    if not isinstance(body.report, dict) or not (body.report.get("lighthouseResult") or body.report.get("audits")):
        raise ApiError(422, "invalid_report", "Paste the JSON from the PageSpeed Insights API (lighthouseResult) or a Lighthouse run (audits)")
    return pagecheck.ingest_lighthouse(body.report)
