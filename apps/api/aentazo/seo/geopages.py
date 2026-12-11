"""Location pages (geo SEO), deterministic: which city pages a site has, how good each one is, which cities still
need one, the location sitemap and a fix-it prompt for the client's coding agent. No network, no model.

    inv = inventory(urls)                                   # {city_slug: [url, …]} from the sitemap
    pattern = url_pattern(inv, site)                        # "/locations/{city}" learnt from the site's own URLs
    check = check_page(html, url, city, kit)                # score, findings (check, severity, evidence, fix)
    plan = plan_page(city, …)                               # new page: URL, title, meta, H1, outline, JSON-LD, needs_data
    xml = sitemap_xml([(url, lastmod), …])                  # sitemap-locations.xml with W3C timestamps
    prompt = fix_prompt(site, platform, rows)               # paste into Claude Code / Cursor / any coding agent

Doorway guard (Google spam policy): a new city page is planned READY only when the business has a real presence in
the city (its address is there) or the client confirmed it serves that city. Big cities added only because they are
big stay "opportunity" until the client confirms, and every ready page still lists the local facts it needs. Pages
whose text is nearly the same as another city page are flagged as doorway risk."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit
from xml.sax.saxutils import escape

from aentazo.platform.extract import page_text, parse_html
from aentazo.seo.cities import City, by_slug, cities, display_name
from aentazo.services.htmlmeta import parse_page
from aentazo.services.text import containment, shingles, word_count

LOCAL_TYPES = {"localbusiness", "professionalservice", "store", "restaurant", "medicalclinic", "dentist", "physician", "school",
               "collegeoruniversity", "educationalorganization", "healthandbeautybusiness", "dayspa", "beautysalon", "autorepair",
               "realestateagent", "legalservice", "attorney", "accountingservice", "financialservice", "homeandconstructionbusiness",
               "plumber", "electrician", "hvacbusiness", "lodgingbusiness", "hotel", "foodestablishment", "cafeorcoffeeshop",
               "sportsactivitylocation", "exercisegym", "hospital", "pharmacy", "veterinarycare", "childcare", "travelagency",
               "employmentagency", "insuranceagency", "movingcompany", "locksmith", "emergencyservice", "automotivebusiness"}
WEIGHTS = {"critical": 30, "major": 12, "minor": 5}
SEVERITY_ORDER = {"critical": 0, "major": 1, "minor": 2}
DUPLICATE_AT = 0.6  # 60%+ of the text shared with another city page: the swap test fails (doorway)
LOW_UNIQUE_AT = 0.4  # 40-60% shared: less than the 60% unique content local SEO practice asks for
WARN_PAGES = 30  # scaled-content quality gates for location pages (adapted from claude-seo seo-local / seo-sitemap)
MAX_PAGES = 50
MIN_WORDS = 300
MAP_HINT = re.compile(r"(?i)google\.[a-z.]+/maps|maps\.google|openstreetmap\.org|map-?embed|\bget directions\b")


def _path_tokens(url: str) -> list[str]:
    return [t for t in re.split(r"[/\-_.]+", urlsplit(url).path.lower()) if t]


def city_in_url(url: str, known: tuple[City, ...] | None = None) -> str | None:
    """The city a URL is about: a city slug or alias as whole path tokens ("/locations/navi-mumbai", "/spa-in-pune")."""
    tokens = _path_tokens(url)
    if not tokens:
        return None
    joined = "-" + "-".join(tokens) + "-"
    best: tuple[int, str] | None = None
    for c in known or cities():
        for name in c.names():
            key = "-" + re.sub(r"[^a-z0-9]+", "-", name).strip("-") + "-"
            if len(key) > 4 and key in joined and (best is None or len(key) > best[0]):
                best = (len(key), c.slug)
    return best[1] if best else None


def inventory(urls: list[str]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    known = cities()
    for u in urls:
        slug = city_in_url(u, known)
        if slug:
            out.setdefault(slug, []).append(u)
    return {k: sorted(v, key=len) for k, v in sorted(out.items())}


def url_pattern(inv: dict[str, list[str]], default: str = "/locations/{city}") -> str:
    """The site's own city-URL pattern: the shortest city URL with its city replaced by {city}; the most common wins."""
    counts: dict[str, int] = {}
    known = by_slug()
    for slug, urls in inv.items():
        path = urlsplit(urls[0]).path
        c = known.get(slug)
        names = [slug] + ([re.sub(r"[^a-z0-9]+", "-", n) for n in c.names()] if c else [])
        for n in sorted(set(names), key=len, reverse=True):
            m = re.search(rf"(?<![a-z0-9]){re.escape(n)}(?![a-z0-9])", path.lower())
            if m:
                pat = path[: m.start()] + "{city}" + path[m.end():]
                counts[pat] = counts.get(pat, 0) + 1
                break
    if not counts:
        return default
    return max(counts.items(), key=lambda kv: (kv[1], -len(kv[0])))[0]


def _types(html: str) -> list[dict[str, Any]]:
    out = []
    for raw in parse_html(html).xpath("//script[@type='application/ld+json']/text()"):
        try:
            data = json.loads(raw)
        except (ValueError, TypeError):
            continue
        stack = data if isinstance(data, list) else [data]
        while stack:
            d = stack.pop(0)
            if isinstance(d, dict):
                out.append(d)
                stack += [v for v in d.get("@graph") or [] if isinstance(v, dict)]
    return out


def _type_names(block: dict[str, Any]) -> list[str]:
    t = block.get("@type")
    return [str(x).lower() for x in (t if isinstance(t, list) else [t]) if x]


def _mentions(text: str | None, city: str) -> bool:
    c = by_slug().get(city)
    names = c.names() if c else (city.replace("-", " "),)
    low = (text or "").lower()
    return any(re.search(rf"(?<![a-z]){re.escape(n)}(?![a-z])", low) for n in names if len(n) >= 3)


def _digits(p: str) -> str:
    return re.sub(r"\D", "", p or "")[-10:]


def lastmod_of(html: str) -> str | None:
    tree = parse_html(html)
    for xp in ("//meta[@property='article:modified_time']/@content", "//meta[@property='og:updated_time']/@content",
               "//meta[@name='last-modified']/@content", "//time[@itemprop='dateModified']/@datetime"):
        v = tree.xpath(xp)
        if v:
            return str(v[0]).strip()
    for b in _types(html):
        if b.get("dateModified"):
            return str(b["dateModified"])
    return None


def check_page(html: str, url: str, city: str, kit: dict[str, Any] | None = None) -> dict[str, Any]:
    """Local SEO checks of one city page. Every finding: check, severity, evidence (what was seen) and fix (what to do)."""
    meta = parse_page(html, url)
    text = page_text(html)
    words = word_count(text)
    blocks = _types(html)
    name = display_name(city)
    findings: list[dict[str, str]] = []

    def add(check: str, severity: str, evidence: str, fix: str) -> None:
        findings.append({"check": check, "severity": severity, "evidence": evidence[:240], "fix": fix})

    robots = " ".join(parse_html(html).xpath("//meta[@name='robots']/@content")).lower()
    if "noindex" in robots:
        add("noindex", "critical", f"meta robots = {robots}", f"Remove noindex so the {name} page can appear in search.")
    if meta.canonical and meta.canonical.rstrip("/") != url.rstrip("/") and urlsplit(meta.canonical).path.rstrip("/") != urlsplit(url).path.rstrip("/"):
        add("canonical_elsewhere", "major", f"canonical = {meta.canonical}", "Point the canonical tag at this page's own URL.")
    if not _mentions(meta.title, city):
        add("city_in_title", "major", f"title = {meta.title or '(none)'}", f"Put the city in the title, e.g. \"<service> in {name} | <brand>\".")
    h1 = meta.h1[0] if meta.h1 else ""
    if not _mentions(h1, city):
        add("city_in_h1", "major", f"H1 = {h1 or '(none)'}", f"Use one H1 that names {name}.")
    if not _mentions(meta.meta_description, city):
        add("city_in_meta", "minor", f"meta description = {meta.meta_description or '(none)'}",
            f"Write a 140-160 character meta description that names {name} and the service.")
    local_blocks = [b for b in blocks if any(t in LOCAL_TYPES or t.endswith(("business", "store", "clinic")) for t in _type_names(b))]
    service_area = [b for b in blocks if b.get("areaServed") or b.get("serviceArea")]
    if not local_blocks and not service_area:
        add("local_schema", "major", "JSON-LD types: " + (", ".join(t for b in blocks for t in _type_names(b)) or "none"),
            f"Add LocalBusiness JSON-LD (name, address, telephone, geo, openingHours) for the {name} branch, or Service JSON-LD "
            f"with areaServed {name} when there is no office there.")
    phones = [_digits(p.get("value") if isinstance(p, dict) else str(p)) for p in ((kit or {}).get("contacts") or {}).get("phones") or []]
    phones = [p for p in phones if len(p) >= 8]
    page_digits = re.sub(r"\D", "", text + " " + " ".join(parse_html(html).xpath("//a[starts-with(@href,'tel:')]/@href")))
    schema_phones = [_digits(str(b.get("telephone"))) for b in blocks if b.get("telephone")]
    if phones and not any(p in page_digits for p in phones) and not set(schema_phones) & set(phones):
        add("nap_phone", "minor", "none of the site's phone numbers is on this page",
            "Show the business name, address and phone (NAP) exactly as on the home page and Google Business Profile.")
    if schema_phones and phones and not set(schema_phones) & set(phones):
        add("nap_mismatch", "major", f"JSON-LD telephone {schema_phones[0]} is not a number the site publishes",
            "Use the same phone number in JSON-LD as on the site and Google Business Profile.")
    has_geo = any(isinstance(b.get("geo"), dict) for b in blocks)
    has_address = any(isinstance(b.get("address"), dict) and b["address"].get("streetAddress") for b in blocks)
    service_area_only = bool(service_area) and not has_address  # a service-area business has no office to put on a map
    if not has_geo and not service_area_only and not MAP_HINT.search(html):
        add("map_or_geo", "minor", "no map embed, directions link or geo coordinates",
            "Add a map embed or a directions link, and geo (latitude/longitude) in the LocalBusiness JSON-LD.")
    if words < MIN_WORDS:
        add("thin", "major", f"{words} words", f"Write at least {MIN_WORDS} words of genuinely local content for {name}: the team "
            "there, local reviews, prices, landmarks, FAQs people in the city ask.")
    if not any("breadcrumblist" in _type_names(b) for b in blocks):
        add("breadcrumb", "minor", "no BreadcrumbList JSON-LD", "Add BreadcrumbList JSON-LD: Home › Locations › " + name + ".")
    modified = lastmod_of(html)
    if not modified:
        add("freshness", "minor", "no dateModified / article:modified_time", "Show a 'Last updated' date and add dateModified to the JSON-LD.")
    score = max(0, 100 - sum(WEIGHTS[f["severity"]] for f in findings))
    return {"url": url, "city": city, "title": meta.title, "h1": h1, "meta_description": meta.meta_description, "words": words,
            "schema_types": sorted({t for b in blocks for t in _type_names(b)}), "lastmod": modified, "score": score,
            "findings": sorted(findings, key=lambda f: SEVERITY_ORDER[f["severity"]]), "_shingles": shingles(text)}


def flag_duplicates(checks: list[dict[str, Any]]) -> None:
    """City pages whose text is nearly the same as another city page: the doorway pattern search engines penalise."""
    for i, a in enumerate(checks):
        for b in checks[i + 1:]:
            sa, sb = a.get("_shingles") or set(), b.get("_shingles") or set()
            if not sa or not sb:
                continue
            sim = max(containment(sa, sb), containment(sb, sa))
            if sim >= DUPLICATE_AT:
                for x, y in ((a, b), (b, a)):
                    x["findings"].insert(0, {"check": "doorway_duplicate", "severity": "critical",
                                             "evidence": f"{round(sim * 100)}% of the text is the same as {y['url']}",
                                             "fix": f"Rewrite the {display_name(x['city'])} page with facts only true for that city "
                                                    "(address, team, reviews, prices, local FAQs). Same text with the city swapped is a doorway page."})
                    x["score"] = max(0, x["score"] - WEIGHTS["critical"])
            elif sim >= LOW_UNIQUE_AT:
                for x, y in ((a, b), (b, a)):
                    if any(f["check"] in ("doorway_duplicate", "low_unique") for f in x["findings"]):
                        continue
                    x["findings"].insert(0, {"check": "low_unique", "severity": "major",
                                             "evidence": f"only {100 - round(sim * 100)}% of the text differs from {y['url']}",
                                             "fix": f"Make at least 60% of the {display_name(x['city'])} page unique: local reviews, team, "
                                                    "projects, prices and questions from that city."})
                    x["score"] = max(0, x["score"] - WEIGHTS["major"])
    for c in checks:
        c.pop("_shingles", None)


def service_phrase(profile: dict[str, Any] | None) -> str:
    p = profile or {}
    ans = p.get("answers") if isinstance(p.get("answers"), dict) else {}
    for v in (ans.get("services"), ans.get("product_types"), p.get("offerings"), p.get("topics")):
        if isinstance(v, list) and v and str(v[0]).strip():
            return str(v[0]).strip()
    return str(p.get("site_type_label") or "Our services").split("(")[0].strip()


def plan_page(city: str, *, site: str, pattern: str, brand: str, service: str, kit: dict[str, Any] | None, confirmed: bool,
              tier: int, reason: str) -> dict[str, Any]:
    """A new city page: URL from the site's own pattern, title/meta/H1, outline, JSON-LD and what it still needs."""
    name = display_name(city)
    c = by_slug().get(city)
    url = site.rstrip("/") + pattern.replace("{city}", city)
    contacts = (kit or {}).get("contacts") or {}
    adr = contacts.get("address") or {}
    has_office = _mentions(str(adr.get("addressLocality") or adr.get("text") or ""), city)
    phone = next((p.get("value") for p in contacts.get("phones") or [] if isinstance(p, dict)), None)
    status = "ready" if (has_office or confirmed) else "opportunity"
    missing: list[str] = []
    if not has_office and not confirmed:
        missing.append(f"confirm that you serve customers in {name}")
    if not has_office:
        missing.append(f"a real local detail for {name} (a review, project, team member or price from there)")
    title = f"{service} in {name} | {brand}"[:65] if brand else f"{service} in {name}"[:65]
    meta = f"{service} in {name}" + (f" from {brand}" if brand else "") + (f". Call {phone}." if phone else ".")
    if has_office:
        block: dict[str, Any] = {"@context": "https://schema.org", "@type": "LocalBusiness", "@id": f"{url}#localbusiness",
                                 "name": f"{brand} {name}".strip(), "url": url,
                                 "branchOf": {"@type": "Organization", "@id": f"{site.rstrip('/')}/#organization", "name": brand or None},
                                 "address": {"@type": "PostalAddress", **{k: v for k, v in adr.items() if k not in ("found_on", "text")}}}
        if adr.get("text") and len(block["address"]) == 1:
            block["address"]["streetAddress"] = adr["text"]
        if phone:
            block["telephone"] = phone
        if contacts.get("geo"):
            block["geo"] = {"@type": "GeoCoordinates", "latitude": contacts["geo"]["latitude"], "longitude": contacts["geo"]["longitude"]}
    else:
        block = {"@context": "https://schema.org", "@type": "Service", "name": f"{service} in {name}", "url": url, "serviceType": service,
                 "provider": {"@type": "Organization", "name": brand or urlsplit(site).hostname, "url": site},
                 "areaServed": {"@type": "City", "name": name, **({"containedInPlace": {"@type": "State", "name": c.state}} if c and c.state else {})}}
        if phone:
            block["provider"]["telephone"] = phone
    crumbs = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "Home", "item": site.rstrip("/") + "/"},
        {"@type": "ListItem", "position": 2, "name": name, "item": url}]}
    outline = [f"H1: {service} in {name}", f"Who we help in {name} and how (2-3 sentences, a real local detail)",
               f"Services available in {name}" + (" with prices" if service else ""),
               f"Why customers in {name} choose {brand or 'us'} (local reviews, results, team)",
               "Address, phone, opening hours and a map" if has_office else f"How we serve {name} (visits, delivery or online) and how to contact us",
               f"FAQs people in {name} ask", "Last updated date"]
    return {"city": city, "city_name": name, "tier": tier, "status": status, "reason": reason, "url": url, "title": title,
            "meta_description": meta[:160], "h1": f"{service} in {name}", "outline": outline, "jsonld": [block, crumbs],
            "needs_data": status != "ready", "missing": missing, "has_office": has_office}


def targets(*, configured: list[str], profile_cities: list[str], answer_cities: list[str], existing: list[str], local: bool,
            expand_big: bool, home_state: str | None, max_cities: int) -> list[tuple[str, int, str, bool]]:
    """(city, tier, why, confirmed) in priority order. Confirmed = the client named it (settings / onboarding answers)."""
    from aentazo.seo.cities import normalise_city

    known = by_slug()
    out: dict[str, tuple[int, str, bool]] = {}

    def add(slug: str, why: str, confirmed: bool) -> None:
        s = normalise_city(slug)
        if not s:
            return
        tier = known[s].tier if s in known else 2
        if s in out:
            if confirmed and not out[s][2]:
                out[s] = (tier, why, True)
            return
        out[s] = (tier, why, confirmed)

    for s in configured:
        add(s, "you listed it in the agent settings", True)
    for s in answer_cities:
        add(s, "you said you serve it during onboarding", True)
    for s in existing:
        add(s, "your site already has a page for it", True)
    for s in profile_cities:
        add(s, "your website mentions it", False)
    if local and expand_big:
        for c in sorted(known.values(), key=lambda c: (c.tier, list(known).index(c.slug))):
            if home_state and c.state == home_state:
                add(c.slug, f"large city in {home_state}, where you are based", False)
        for c in [c for c in known.values() if c.tier == 1]:
            add(c.slug, "one of the largest cities (highest search demand)", False)
    ranked = sorted(out.items(), key=lambda kv: (not kv[1][2], kv[1][0]))
    return [(s, t, why, conf) for s, (t, why, conf) in ranked][:max_cities]


def sitemap_xml(entries: list[tuple[str, str | None]]) -> str:
    """sitemap-locations.xml: one <url> per page, <lastmod> as a W3C datetime (the page's own date, else now)."""
    now = datetime.now(UTC).replace(microsecond=0).isoformat()
    rows = []
    for url, lastmod in entries:
        lm = (lastmod or now).strip()
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", lm):
            lm += "T00:00:00+00:00"
        rows.append(f"  <url>\n    <loc>{escape(url)}</loc>\n    <lastmod>{escape(lm)}</lastmod>\n  </url>")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "\n".join(rows) + "\n</urlset>\n")


PLATFORM_HINT = {
    "nextjs": "This is a Next.js site. Put page metadata in `generateMetadata`, JSON-LD in a <script type=\"application/ld+json\"> "
              "in the page component, and serve the sitemap from app/sitemap-locations.xml/route.ts (or add the URLs to app/sitemap.ts).",
    "wordpress": "This is a WordPress site. Use the SEO plugin already installed (Yoast / Rank Math) for titles, meta descriptions and "
                 "schema where it supports it; add custom JSON-LD with a small mu-plugin; register the sitemap with the plugin.",
}


def fix_prompt(site: str, platform: str | None, checks: list[dict[str, Any]], plans: list[dict[str, Any]], sitemap: str | None) -> str:
    """A prompt the client pastes into their own coding agent (Claude Code, Cursor, Copilot…) to make every change."""
    lines = [f"You are working on the website {site}. Make these location-page (local SEO) changes. Keep the existing design and "
             "components; do not invent facts (addresses, phone numbers, reviews, prices): where a value is missing, leave a clear TODO.",
             ""]
    hint = PLATFORM_HINT.get(str(platform or ""))
    if hint:
        lines += [hint, ""]
    todo = [c for c in checks if c.get("findings")]
    if todo:
        lines.append("## Fix existing city pages")
        for c in todo:
            lines.append(f"- {c['url']}")
            for f in c["findings"][:8]:
                lines.append(f"  - [{f['severity']}] {f['fix']} (now: {f['evidence']})")
        lines.append("")
    ready = [p for p in plans if p["status"] == "ready"]
    if ready:
        lines.append("## Create these city pages (one page each, unique local content, no copy-paste between cities)")
        for p in ready:
            lines += [f"- {p['url']}", f"  - title: {p['title']}", f"  - meta description: {p['meta_description']}", f"  - H1: {p['h1']}",
                      "  - sections: " + " · ".join(p["outline"][1:]),
                      "  - JSON-LD: " + json.dumps(p["jsonld"], ensure_ascii=False)]
            if p["missing"]:
                lines.append("  - still needed from the business: " + "; ".join(p["missing"]))
        lines.append("")
    if sitemap:
        lines += ["## Location sitemap", "Serve this as /sitemap-locations.xml, list it in robots.txt (`Sitemap: " + site.rstrip("/") +
                  "/sitemap-locations.xml`) and in the sitemap index. Update <lastmod> whenever a page changes.", "```xml", sitemap.strip(), "```", ""]
    lines.append("Link every city page from a /locations hub page and from the footer. When done, list the files you changed.")
    return "\n".join(lines)
