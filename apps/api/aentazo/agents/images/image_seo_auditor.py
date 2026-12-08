"""Image SEO Auditor (@self step): turn the image findings into one reviewable table and a report.

The team before it did the work: url_source (own site pages, sitemap) → page_fetch → image_audit (the rules, file sizes) →
alt_text_write (a suggested alt text for images whose alt is missing or poor). Here: attach the suggestion (`suggested_alt`, with the
reminder that the text model cannot see the picture: review it), write one record per image to the audit dataset (url, page, severity,
issues, concrete fixes) and a Markdown report through `call.output("report", ...)`: counts by severity and check, then the worst
images with their page, issue and fix. Findings are advice: nothing on the website is changed."""

from __future__ import annotations

from collections import Counter
from typing import Any

from aentazo.core.db import utcnow
from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem
from aentazo.scraper.images import filename

SEV = ("critical", "major", "minor", "ok")


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    audited = [it for it in items if it.data.get("severity") in SEV and it.url]
    if not audited:
        call.notes.append("No images were audited: check the website URL, its sitemap and that the pages have images")
        return []
    today = utcnow().isoformat(timespec="seconds")
    records: list[tuple[dict[str, Any], str]] = []
    for it in audited:
        d = it.data
        cands = (d.get("image_candidates") or {}).get("img") or []
        if d.get("needs_alt") and cands and cands[0].get("alt"):
            d["suggested_alt"] = cands[0]["alt"]
        d.pop("image_candidates", None)
        d.pop("image_slots", None)
        it.title = (d.get("alt") or filename(it.url or ""))[:120]
        records.append(({"url": it.url, "page_url": d["page_url"], "page_count": d["page_count"], "severity": d["severity"],
                         "issues": [i["check"] for i in d["issues"]], "fixes": d.get("fixes") or "", "alt": d.get("alt") or "",
                         "suggested_alt": d.get("suggested_alt") or "", "width": d.get("width"), "height": d.get("height"),
                         "format": d.get("format") or "", "bytes": d.get("bytes"), "status": d.get("status"), "audited_at": today}, d["page_url"]))
    ds = str(call.setting("audit_dataset", "") or "")
    saved = None
    if ds:
        saved = await call.tool("dataset.upsert", summary=lambda r: dict(r), dataset_id=ds, records=records)
    else:
        call.notes.append("No audit dataset configured: findings are on this run only")

    by_sev = Counter(it.data["severity"] for it in audited)
    by_check = Counter(i["check"] for it in audited for i in it.data["issues"])
    report = [f"# {call.primary.name}", "", f"- Images audited: **{len(audited)}** · critical: **{by_sev['critical']}** · major: **{by_sev['major']}**"
              f" · minor: **{by_sev['minor']}** · fine: **{by_sev['ok']}**"]
    if saved:
        report.append(f"- Audit dataset: {saved.get('created', 0)} new, {saved.get('updated', 0)} updated")
    if by_check:
        report += ["", "## Most common problems", ""] + [f"- {c.replace('_', ' ')}: {n} image(s)" for c, n in by_check.most_common(10)]
    worst = [it for it in audited if it.data["severity"] != "ok"][:25]
    if worst:
        report += ["", "## Fix these first", "", "| Severity | Image | Page | Problem | Fix |", "| --- | --- | --- | --- | --- |"]
        for it in worst:
            d = it.data
            top = d["issues"][0]
            fix = top["fix"] + (f" Suggested alt (review it, the model cannot see the picture): “{d['suggested_alt']}”" if d.get("suggested_alt") and top["check"] in
                                ("missing_alt", "empty_alt", "poor_alt", "alt_keyword_stuffing") else "")
            report.append(f"| {d['severity']} | [{filename(it.url or '')[:40]}]({it.url}) | {d['page_url']} | {top['detail'][:90]} | {fix[:220]} |")
    call.output("report", "\n".join(r.replace("\n", " ") if r.startswith("|") else r for r in report))
    call.shared["image_audit"] = {"images": len(audited), **{s: by_sev[s] for s in SEV}}
    await call.log(f"{len(audited)} image(s) audited: {by_sev['critical']} critical, {by_sev['major']} major, {by_sev['minor']} minor")
    return audited
