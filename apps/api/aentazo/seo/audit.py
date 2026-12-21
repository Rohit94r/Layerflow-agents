"""Site audit checks beyond the on-page basics of app/platform/kinds/site_auditor.analyze_page: indexability,
hreflang, image alt coverage, duplicate content fingerprints and broken internal links. Every finding carries the
page URL and the evidence (the offending value), never a guess."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urljoin, urlsplit

from aentazo.platform.extract import page_text, parse_html
from aentazo.seo import guide, pagecheck
from aentazo.platform.kinds.site_auditor import CHECKS, SEVERITY_ORDER
from aentazo.platform.webparse import page_links
from aentazo.services.canonical import canonicalize
from aentazo.services.dedupe import fingerprint, hamming
from aentazo.services.htmlmeta import parse_page
from aentazo.services.seo_rules import META_MAX, META_MIN, TITLE_MAX, TITLE_MIN
from aentazo.services.text import word_count

EXTRA_CHECKS: dict[str, tuple[str, str, str, str]] = {
    "unreachable": ("Unreachable pages", "critical", "The page could not be fetched", "Check the server, DNS and robots.txt"),
    "not_indexable": ("Not indexable", "major", "noindex or a canonical pointing elsewhere", "Remove noindex / point the canonical to itself"),
    "hreflang_invalid": ("Invalid hreflang", "minor", "hreflang values that are not language(-region) codes or relative links",
                         "Use codes like en-IN and absolute URLs"),
    "missing_alt": ("Images without alt text", "minor", "Images with an empty or missing alt attribute", "Describe every content image"),
    "duplicate_content": ("Duplicate content", "major", "Pages whose text is a near copy of another page",
                          "Merge the pages or canonicalise one to the other"),
    "redirected": ("Redirected URLs", "minor", "The URL redirects instead of answering directly", "Link to the final URL; use 301 for permanent moves"),
    "redirect_chain": ("Redirect chains and loops", "major", "More than one redirect in a row, or a loop", "Redirect straight to the final URL"),
    "blocked_by_robots": ("Blocked by robots.txt", "major", "robots.txt disallows the page for crawlers", "Remove the Disallow rule if the page should rank"),
    "not_in_sitemap": ("Indexable but not in the sitemap", "minor", "The page is indexable and linked but missing from the sitemap", "Add it to the sitemap"),
    "orphan": ("Orphan pages", "minor", "No internal link points to the page", "Link to it from related pages"),
    "form_no_labels": ("Form fields without labels", "major", "Visitors using screen readers or autofill cannot tell what a field is", "Add a label to every field"),
    "form_get_method": ("Contact form sends data in the URL", "major", "Personal data in the address bar ends up in logs and history", "Use POST"),
    "form_no_spam_guard": ("Form without spam protection", "minor", "No captcha or honeypot seen", "Add a honeypot or captcha"),
    "form_input_types": ("Wrong input types", "minor", "Email/phone typed as plain text", "Use the matching input type"),
    "form_many_fields": ("Long form", "minor", "Many fields lower completion", "Ask only what you need"),
    "form_no_action": ("Form destination not visible", "minor", "The form is submitted by JavaScript, so its destination cannot be checked from the page", "Test a real submission"),
    "no_analytics": ("No analytics tag", "minor", "No GA4 or GTM snippet found on any crawled page", "Install one tag"),
    "legacy_analytics": ("Legacy Universal Analytics tag", "major", "UA tags stopped collecting data", "Move to GA4"),
    "duplicate_tracking": ("Duplicate tracking tag", "major", "The same tag loads or is configured twice, so events double count", "Keep one"),
    "tracking_overlap": ("GA4 and GTM on the same page", "minor", "Page views double if both send them", "Fire GA4 from one place"),
    "no_lead_event": ("Lead form without a conversion event", "minor", "No generate_lead event can be seen for a lead form", "Fire it after a confirmed submission"),
    "render_blocking_scripts": ("Render-blocking scripts", "minor", "Scripts in <head> without async/defer delay first paint", "Add defer or async"),
    "no_image_dimensions": ("Images without dimensions", "minor", "The layout can shift as images load", "Set width and height"),
    "lcp_image_lazy": ("Main image is lazy-loaded", "major", "The likely LCP image is delayed", "Load it eagerly with high priority"),
    "font_display": ("Fonts without display=swap", "minor", "Text can stay invisible while fonts load", "Add display=swap"),
    "embed_not_lazy": ("Embeds not lazy-loaded", "minor", "Videos and maps load before they are needed", "Add loading=lazy"),
    "heavy_third_party": ("Many third-party scripts", "minor", "Scripts from many hosts add blocking time", "Remove unused tags"),
    "no_viewport": ("No mobile viewport tag", "major", "Phones render a shrunken desktop page", "Add the viewport meta tag"),
    "no_primary_cta": ("No clear primary action", "minor", "No action with a clear verb in the first screen", "Add one primary CTA"),
    "vague_cta": ("Generic button text", "minor", "Buttons that do not say what happens next", "Name the outcome"),
    "no_social_proof": ("No proof near the offer", "minor", "No testimonial, rating or logos found", "Add proof near the CTA"),
    "weak_promise": ("Unclear promise", "minor", "No single headline plus supporting line stating the offer", "State the offer in the H1"),
}
ALL_CHECKS: dict[str, tuple[str, str, str, str]] = {**CHECKS, **EXTRA_CHECKS}
HREFLANG_RE = re.compile(r"^(x-default|[a-z]{2,3}(-[A-Za-z]{2}|-[A-Za-z]{4})?)$")
DUPLICATE_DISTANCE = 3
MIN_WORDS_FOR_DUPLICATE = 40


def severity(check: str, *, alt_coverage: float | None = None) -> str:
    if check == "missing_alt" and alt_coverage is not None and alt_coverage < 50:
        return "major"
    return ALL_CHECKS.get(check, ("", "minor", "", ""))[1]


def worst(severities: list[str]) -> str:
    return min(severities, key=lambda s: SEVERITY_ORDER.get(s, 9)) if severities else "ok"


def indexability(html: str, url: str) -> tuple[bool, list[str]]:
    """(indexable, reasons). noindex in meta robots/googlebot, or a canonical that points to another URL."""
    tree = parse_html(html)
    reasons = []
    for el in tree.xpath("//meta[@name]"):
        name = (el.get("name") or "").lower()
        if name in ("robots", "googlebot") and "noindex" in (el.get("content") or "").lower():
            reasons.append(f'<meta name="{name}" content="{el.get("content")}">')
    canon = parse_page(html, url).canonical
    if canon:
        absolute = urljoin(url, canon)
        if canonicalize(absolute) != canonicalize(url):
            reasons.append(f"canonical points to {absolute}")
    return not reasons, reasons


def hreflang(html: str, url: str) -> tuple[list[dict[str, str]], list[str]]:
    """(entries, problems) of <link rel="alternate" hreflang=…>."""
    tree = parse_html(html)
    entries, problems = [], []
    for el in tree.xpath("//link[@hreflang]"):
        if "alternate" not in (el.get("rel") or "").lower():
            continue
        lang, href = (el.get("hreflang") or "").strip(), (el.get("href") or "").strip()
        entries.append({"hreflang": lang, "href": href})
        if not HREFLANG_RE.match(lang):
            problems.append(f'hreflang="{lang}" is not a language(-region) code')
        if not href.startswith(("http://", "https://")):
            problems.append(f'hreflang="{lang}" href "{href}" is not an absolute URL')
    if entries and not any(canonicalize(urljoin(url, e["href"])) == canonicalize(url) for e in entries if e["href"]):
        problems.append("the hreflang set does not include this page itself")
    return entries, problems


def alt_coverage(html: str, url: str) -> tuple[float | None, list[str]]:
    """(% of images with non-empty alt, srcs missing alt). None when the page has no images."""
    tree = parse_html(html)
    imgs = [i for i in tree.xpath("//img") if (i.get("src") or i.get("data-src"))]
    if not imgs:
        return None, []
    missing = [urljoin(url, i.get("src") or i.get("data-src") or "") for i in imgs if not (i.get("alt") or "").strip()]
    return round(100 * (len(imgs) - len(missing)) / len(imgs), 1), missing


def content_fingerprint(html: str) -> tuple[str, int]:
    text = page_text(html)
    return fingerprint(text), word_count(text)


def same_site_links(html: str, url: str) -> list[tuple[str, str]]:
    return page_links(parse_html(html), url, same_site=True)


def page_findings(url: str, status: int | None, html: str | None, base: dict[str, Any] | None, fetch_error: str | None) -> dict[str, Any]:
    """Findings of one page from analyze_page's issues (`base`) + the extra checks (without cross-page checks)."""
    findings: list[dict[str, str]] = []
    out: dict[str, Any] = {"url": url, "status": status, "title": None, "indexable": False, "alt_coverage": None, "fingerprint": None,
                           "words": 0, "hreflang": []}
    if status is not None and status >= 400:
        findings.append({"check": "broken", "severity": "critical", "evidence": f"HTTP {status}"})
        out["findings"] = findings
        return out
    if html is None or status is None:
        findings.append({"check": "unreachable", "severity": "critical", "evidence": fetch_error or "no response"})
        out["findings"] = findings
        return out
    meta = parse_page(html, url)
    out["title"] = meta.title
    for issue in (base or {}).get("issues") or []:
        if issue == "broken":
            continue
        evidence = {
            "missing_title": "no <title> tag",
            "title_length": f"title is {len(meta.title or '')} characters (keep {TITLE_MIN}–{TITLE_MAX}): {meta.title}",
            "missing_meta": 'no <meta name="description">',
            "meta_length": f"description is {len(meta.meta_description or '')} characters (keep {META_MIN}–{META_MAX})",
            "missing_h1": "no <h1> heading",
            "multiple_h1": f"{len(meta.h1)} <h1> headings: " + " | ".join(meta.h1[:3]),
            "missing_canonical": 'no <link rel="canonical">',
            "missing_og": "no og:title / og:description / og:image",
            "missing_jsonld": "no application/ld+json block",
            "thin_content": f"{meta.word_count} words in paragraphs",
        }.get(issue, issue)
        findings.append({"check": issue, "severity": severity(issue), "evidence": evidence})
    indexable, reasons = indexability(html, url)
    out["indexable"] = indexable
    if not indexable:
        findings.append({"check": "not_indexable", "severity": severity("not_indexable"), "evidence": "; ".join(reasons)})
    entries, problems = hreflang(html, url)
    out["hreflang"] = entries
    if problems:
        findings.append({"check": "hreflang_invalid", "severity": severity("hreflang_invalid"), "evidence": "; ".join(problems[:4])})
    cov, missing = alt_coverage(html, url)
    out["alt_coverage"] = cov
    if missing:
        findings.append({"check": "missing_alt", "severity": severity("missing_alt", alt_coverage=cov),
                         "evidence": f"{len(missing)} image(s) without alt: " + ", ".join(missing[:3])})
    fp, words = content_fingerprint(html)
    out["fingerprint"], out["words"] = fp, words
    out["findings"] = findings
    plat = guide.detect_platform(html)
    out["platform"] = plat
    perf = pagecheck.perf_hints(html, url)
    frm = pagecheck.forms(html, url)
    trk = pagecheck.tracking(html)
    cro = pagecheck.cro(html, url)
    findings += perf["findings"] + frm["findings"] + [f for f in trk["findings"] if f["check"] != "no_analytics"] + pagecheck.lead_event_findings(trk, bool(frm["forms"])) + cro["findings"]
    out["forms"], out["test_matrix"], out["tracking"], out["cro"], out["perf_source"] = frm["forms"], frm["test_matrix"], trk, cro, perf["evidence_source"]
    return out


def cross_page_findings(pages: list[dict[str, Any]], html_by_url: dict[str, str], status_by_url: dict[str, int | None]) -> None:
    """Adds duplicate_content and broken_links findings in place (needs every page of the crawl)."""
    known = [p for p in pages if p.get("fingerprint") and int(p.get("words") or 0) >= MIN_WORDS_FOR_DUPLICATE]
    for i, a in enumerate(known):
        for b in known[i + 1:]:
            if a["fingerprint"] == "0" * 16:
                continue
            if hamming(a["fingerprint"], b["fingerprint"]) <= DUPLICATE_DISTANCE:
                for x, y in ((a, b), (b, a)):
                    x["findings"].append({"check": "duplicate_content", "severity": severity("duplicate_content"),
                                          "evidence": f"text matches {y['url']} (fingerprint {x['fingerprint']})"})
    status_canon = {canonicalize(u): s for u, s in status_by_url.items()}
    for p in pages:
        html = html_by_url.get(p["url"])
        if not html or (p.get("status") or 0) >= 400:
            continue
        bad = []
        for link, _anchor in same_site_links(html, p["url"]):
            s = status_canon.get(canonicalize(link))
            if s is not None and s >= 400:
                bad.append(f"→ {link} ({s})")
        if bad:
            p["findings"].append({"check": "broken_links", "severity": severity("broken_links"), "evidence": "; ".join(bad[:5])})


def site_findings(pages: list[dict[str, Any]]) -> dict[str, Any]:
    """Site-wide checks that one page cannot decide: is there ANY analytics tag; the platform; the lead-tracking spec."""
    ok = [p for p in pages if p.get("tracking")]
    if ok and not any(t["ga4_ids"] or t["gtm_ids"] or t["ua_ids"] for t in (p["tracking"] for p in ok)):
        first = ok[0]
        first["findings"].append({"check": "no_analytics", "severity": "minor",
                                  "evidence": f"none of the {len(ok)} crawled page(s) loads a GA4, GTM or Universal Analytics tag"})
    platforms = [p["platform"] for p in ok if p.get("platform") and p["platform"] != "generic"]
    platform = max(set(platforms), key=platforms.count) if platforms else "generic"
    return {"platform": platform, "platform_name": guide.PLATFORM_NAMES[platform], "event_spec": pagecheck.event_spec(),
            "forms": [f for p in ok for f in p.get("forms") or []], "test_matrix": [r for p in ok for r in p.get("test_matrix") or []]}


def finalize(page: dict[str, Any], platform: str | None = None) -> dict[str, Any]:
    plat = platform or page.get("platform") or "generic"
    for f in page["findings"]:
        guide.enrich(f, platform=plat, fix=ALL_CHECKS.get(f["check"], ("", "", "", ""))[3] or None)
    page["issues"] = list(dict.fromkeys(f["check"] for f in page["findings"]))
    page["severity"] = worst([f["severity"] for f in page["findings"]])
    return page


def site_of(url: str) -> str:
    parts = urlsplit(url or "")
    return f"{parts.scheme}://{parts.netloc}" if parts.scheme and parts.netloc else ""


def report_markdown(site: str, pages: list[dict[str, Any]], extra: dict[str, Any] | None = None) -> str:
    """The audit report. Every check group uses the standard fields: evidence per page, then assumption, fix, where to apply
    on this site's platform, priority and how to verify. `extra` carries the site-level parts (matrix, forms, plans)."""
    extra = extra or {}
    by_check: dict[str, list[dict[str, Any]]] = {}
    for p in pages:
        for f in p["findings"]:
            by_check.setdefault(f["check"], []).append({"url": p["url"], **f})
    counts = {s: sum(1 for p in pages if p["severity"] == s) for s in ("critical", "major", "minor", "ok")}
    lines = [f"# Site audit: {site or 'website'}", "",
             f"{len(pages)} page(s) audited · {counts['critical']} critical · {counts['major']} major · {counts['minor']} minor · "
             f"{counts['ok']} without issues", ""]
    if extra.get("platform_name") and extra.get("platform") != "generic":
        lines += [f"Platform detected: **{extra['platform_name']}**. Fix locations below are for {extra['platform_name']}.", ""]
    lines += ["Every finding lists its evidence. Assumptions say what a static read of the HTML cannot see. " + guide.OUTCOME, ""]
    for check, rows in sorted(by_check.items(), key=lambda kv: (SEVERITY_ORDER.get(severity(kv[0]), 9), kv[0])):
        title, sev, why, fix = ALL_CHECKS.get(check, (check, "minor", "", ""))
        first = rows[0]
        lines += [f"## {title} ({len(rows)}, {sev}, {first.get('priority', 'P3')})", "", f"{why}. Fix: {fix}.", "",
                  f"- **Where to apply:** {first.get('where', '')}", f"- **Assumption:** {first.get('assumption', '')}", f"- **How to verify:** {first.get('how_to_verify', '')}", ""]
        lines += [f"- {r['url']}: {r['evidence']}" for r in rows[:20]] + [""]
    matrix = extra.get("indexability") or []
    if matrix:
        bad = [r for r in matrix if r["verdict"] != "indexable"]
        lines += ["## Indexability matrix", "", f"{len(matrix) - len(bad)} of {len(matrix)} page(s) indexable. Verdict = the first reason found, in this order: blocked by robots.txt, unreachable, HTTP error, redirected, noindex, canonical elsewhere.", "",
                  "| URL | Status | robots.txt | Meta robots | Canonical | In sitemap | Inbound | Verdict |", "| --- | --- | --- | --- | --- | --- | --- | --- |"]
        for r in matrix[:60]:
            lines.append(f"| {r['url']} | {r['status'] or '-'} | {r['robots_txt']} | {r['meta_robots'] or '-'} | {r['canonical_state']} | "
                         f"{'yes' if r['in_sitemap'] else 'no' if r['in_sitemap'] is False else '?'} | {r['inbound_links'] if r['inbound_links'] is not None else '?'} | {r['verdict']}{(': ' + '; '.join(r['reasons'])) if r['reasons'] else ''} |")
        lines += ["", "_X-Robots-Tag headers are not captured by the fetcher; check them for any page that is missing from Google._", ""]
    forms_ = extra.get("forms") or []
    if forms_:
        lines += ["## Lead forms", ""] + [f"- {f['page']} · {f['id']}: {f['fields']} field(s), {f['required_fields']} required, routing: {f['routing']}, spam guard: {f['spam_guard']}" for f in forms_[:20]] + [""]
        tm = extra.get("test_matrix") or []
        if tm:
            lines += ["### Form test matrix (run before trusting the form)", "", "| Form | Case | Input | Expect | Downstream check |", "| --- | --- | --- | --- | --- |"]
            lines += [f"| {t['form']} | {t['case']} | {t['input']} | {t['expect']} | {t['verify_downstream']} |" for t in tm[:28]]
            lines += ["", "A thank-you page is not proof that the lead arrived: confirm the row in your email/CRM/webhook for the valid case. Not verified by this audit.", ""]
    spec = extra.get("event_spec")
    if spec and (forms_ or extra.get("tracking_ids")):
        lines += ["## Lead tracking spec (GA4 / GTM)", "", f"**A conversion is:** {spec['conversion']}", "", "Events:", ""]
        lines += [f"- `{e['name']}` when {e['when']} (params: {', '.join(e['params'])}){' · key event' if e['key_event'] else ''}" for e in spec["events"]]
        lines += ["", "Avoid double counting:"] + [f"- {d}" for d in spec["dedupe"]] + ["", f"Privacy: {spec['privacy']}", "", "Validate:"] + [f"- {v['case']}: {v['expect']}" for v in spec["validation"]] + ["", f"Reconcile: {spec['reconcile']}", ""]
    cro_pages = [p for p in pages if (p.get("cro") or {}).get("applicable")]
    if cro_pages:
        plan = next((p["cro"]["test_plan"] for p in cro_pages if p["cro"].get("test_plan") and p["cro"]["findings"]), None)
        if plan:
            lines += ["## Conversion test plan (one variable)", "", f"Change only: **{plan['change_one_variable']}**. Hypothesis: {plan['hypothesis']}.", f"Primary metric: {plan['primary_metric']}.", "", "Guardrails:"]
            lines += [f"- {g}" for g in plan["guardrails"]] + ["", "Rules:"] + [f"- {r}" for r in plan["rules"]] + ["", plan["outcome"], ""]
    return "\n".join(lines).strip()
