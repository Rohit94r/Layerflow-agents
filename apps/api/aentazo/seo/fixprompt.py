"""What to fix on the client's website, and one prompt their own coding agent can apply (pure functions).

Clients often have a developer or a coding agent (Claude Code, Cursor, Copilot) but no SEO person. Instead of a long
report, every room can hand over a ready prompt: the exact pages, what is wrong (the evidence) and what to change,
written for the site's platform. Nothing is invented: missing facts become TODOs for the developer.

    fixes = site_fixes([(url, html), …])                     # audit findings per page, each with a fix
    text = coding_prompt(site, "nextjs", fixes)              # paste into a coding agent
    text = coding_prompt(site, platform, rows_to_fixes(audit_rows))   # from the seo-audit dataset
"""

from __future__ import annotations

from typing import Any

from aentazo.platform.kinds.site_auditor import SEVERITY_ORDER, analyze_page
from aentazo.seo import audit

PLATFORM_NOTES = {
    "nextjs": "The site is built with Next.js. Set titles and descriptions with `metadata` / `generateMetadata`, put JSON-LD in a "
              "<script type=\"application/ld+json\"> in the page component, canonicals with `alternates.canonical`, images with next/image "
              "(always an alt).",
    "wordpress": "The site runs on WordPress. Use the installed SEO plugin (Yoast / Rank Math) for titles, descriptions, canonicals and "
                 "schema; edit the theme only where the plugin cannot help; add alt text in the media library.",
    "shopify": "The site runs on Shopify. Edit titles and descriptions in each product / collection's 'Search engine listing', and "
               "theme.liquid / sections for structured data.",
}


def fix_for(check: str) -> str:
    entry = audit.ALL_CHECKS.get(check)
    return entry[3] if entry else check.replace("_", " ")


def label_for(check: str) -> str:
    entry = audit.ALL_CHECKS.get(check)
    return entry[0] if entry else check.replace("_", " ").capitalize()


def site_fixes(pages: list[tuple[str, str]]) -> list[dict[str, Any]]:
    """Per page: every finding (check, label, severity, evidence, fix), worst first. Pages without findings are left out."""
    out = []
    for url, html in pages:
        if not url or not html:
            continue
        base = analyze_page(html, url, 200)
        page = audit.page_findings(url, 200, html, base, None)
        findings = [{**f, "label": label_for(f["check"]), "fix": fix_for(f["check"])} for f in page.get("findings") or []]
        if findings:
            findings.sort(key=lambda f: SEVERITY_ORDER.get(f["severity"], 9))
            out.append({"url": url, "title": page.get("title"), "findings": findings})
    out.sort(key=lambda p: min(SEVERITY_ORDER.get(f["severity"], 9) for f in p["findings"]))
    return out


def rows_to_fixes(audit_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """seo-audit dataset rows (url, issues, severity) → the site_fixes shape (evidence = the issue list)."""
    out = []
    for r in audit_rows:
        issues = [str(i) for i in r.get("issues") or [] if str(i)]
        if not r.get("url") or not issues:
            continue
        out.append({"url": r["url"], "title": r.get("title"), "findings": [
            {"check": i, "label": label_for(i), "severity": audit.severity(i), "evidence": label_for(i), "fix": fix_for(i)} for i in issues]})
    out.sort(key=lambda p: min(SEVERITY_ORDER.get(f["severity"], 9) for f in p["findings"]))
    return out


def coding_prompt(site: str, platform: str | None, fixes: list[dict[str, Any]], *, extra: list[str] | None = None, limit: int = 40) -> str:
    lines = [f"You are working on the website {site}. Apply these SEO fixes. Keep the existing design, copy and components; change "
             "only what each item says. Never invent facts (prices, addresses, reviews, statistics): where a value is missing, leave a "
             "clear TODO comment. Do not touch dependencies, secrets or database migrations.", ""]
    note = PLATFORM_NOTES.get(str(platform or "").lower())
    if note:
        lines += [note, ""]
    if fixes:
        lines.append("## Page fixes (worst first)")
        for p in fixes[:limit]:
            lines.append(f"- {p['url']}")
            for f in p["findings"][:8]:
                lines.append(f"  - [{f['severity']}] {f['label']}: {f['fix']} (now: {f['evidence']})")
        if len(fixes) > limit:
            lines.append(f"- … and {len(fixes) - limit} more page(s) with the same kinds of issues: apply the same fixes there.")
        lines.append("")
    for block in extra or []:
        if block.strip():
            lines += [block.strip(), ""]
    lines.append("When you are done, list every file you changed and what you changed in it, so the SEO room can verify the live pages.")
    return "\n".join(lines)


def summary(fixes: list[dict[str, Any]]) -> dict[str, int]:
    counts = {"pages": len(fixes), "critical": 0, "major": 0, "minor": 0}
    for p in fixes:
        for f in p["findings"]:
            if f["severity"] in counts:
                counts[f["severity"]] += 1
    return counts
