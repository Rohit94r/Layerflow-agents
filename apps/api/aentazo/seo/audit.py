"""Site audit checks beyond the on-page basics of app/platform/kinds/site_auditor.analyze_page: indexability,
hreflang, image alt coverage, duplicate content fingerprints and broken internal links. Every finding carries the
page URL and the evidence (the offending value), never a guess."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urljoin, urlsplit

from aentazo.platform.extract import page_text, parse_html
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


def finalize(page: dict[str, Any]) -> dict[str, Any]:
    page["issues"] = list(dict.fromkeys(f["check"] for f in page["findings"]))
    page["severity"] = worst([f["severity"] for f in page["findings"]])
    return page


def site_of(url: str) -> str:
    parts = urlsplit(url or "")
    return f"{parts.scheme}://{parts.netloc}" if parts.scheme and parts.netloc else ""


def report_markdown(site: str, pages: list[dict[str, Any]]) -> str:
    by_check: dict[str, list[str]] = {}
    for p in pages:
        for f in p["findings"]:
            by_check.setdefault(f["check"], []).append(p["url"])
    counts = {s: sum(1 for p in pages if p["severity"] == s) for s in ("critical", "major", "minor", "ok")}
    lines = [f"# Site audit: {site or 'website'}", "",
             f"{len(pages)} page(s) audited · {counts['critical']} critical · {counts['major']} major · {counts['minor']} minor · "
             f"{counts['ok']} without issues", ""]
    for check, urls in sorted(by_check.items(), key=lambda kv: (SEVERITY_ORDER.get(severity(kv[0]), 9), kv[0])):
        title, sev, why, fix = ALL_CHECKS.get(check, (check, "minor", "", ""))
        lines += [f"## {title} ({len(urls)}, {sev})", "", f"{why}. Fix: {fix}.", ""] + [f"- {u}" for u in urls[:20]] + [""]
    return "\n".join(lines).strip()
