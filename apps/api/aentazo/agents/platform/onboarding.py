"""Client Onboarding (onboarding), the lead's own step after sitemap_read → page_fetch → html_extract.

Reads what the provider's website actually says and proposes a starting configuration for the SEO and Lead rooms.
Nothing is invented: every proposed value carries evidence (which page, which text). What the site does not show is
left empty for the client to fill in. The model only describes the brand voice from the page text (with a
deterministic "not enough text" fallback); cities, courses, feeds, sitemaps, platform and fields are rules.
Output: ONE item, data.proposal (the OnboardingProposal shape of the dashboard)."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urljoin, urlsplit

from pydantic import BaseModel, Field

from aentazo.harness.budgets import BudgetExceeded
from aentazo.harness.context import AgentCall
from aentazo.seo import brand as brandkit
from aentazo.seo import fixprompt
from aentazo.seo import profile as biz
from aentazo.seo.cities import display_name, mentioned
from aentazo.platform.extract import page_text, parse_html
from aentazo.platform.flow import FlowItem
from aentazo.platform.tools import ToolNotAllowed
from aentazo.queue.jobs import JobError, RetryableError
from aentazo.services.fetcher import FetchError
from aentazo.services.htmlmeta import parse_page
from aentazo.services.text import word_count

# course key → patterns as people write them on Indian education sites
COURSES: dict[str, tuple[str, ...]] = {
    "btech": (r"\bb\.?\s?tech\b", r"bachelor of technology", r"bachelor of engineering"),
    "mtech": (r"m\.?\s?tech", r"master of technology"),
    "mba": (r"\bmba\b", r"master of business administration", r"\bpgdm\b"),
    "bba": (r"\bbba\b", r"bachelor of business administration"),
    "bca": (r"\bbca\b", r"bachelor of computer applications"),
    "mca": (r"\bmca\b", r"master of computer applications"),
    "mbbs": (r"\bmbbs\b",),
    "bcom": (r"b\.?\s?com\b", r"bachelor of commerce"),
    "bsc": (r"b\.?\s?sc\b", r"bachelor of science"),
    "msc": (r"m\.?\s?sc\b", r"master of science"),
    "law": (r"\bllb\b", r"\bll\.b\b", r"\blaw (course|college|degree|programme|program)s?\b"),
    "design": (r"\bb\.?\s?des\b", r"\bfashion design\b", r"\bdesign course"),
    "nursing": (r"\bnursing\b", r"\bgnm\b", r"\banm\b"),
    "pharmacy": (r"\bb\.?\s?pharm", r"\bd\.?\s?pharm", r"\bpharmacy\b"),
    "architecture": (r"\bb\.?\s?arch\b", r"\barchitecture\b"),
    "hotel_management": (r"hotel management", r"\bbhm\b"),
}
# dataset field → evidence patterns (numeric facts the site publishes)
FIELD_SIGNALS: dict[str, tuple[str, ...]] = {
    "fees_total": (r"\bfees?\b[^.\n]{0,40}(₹|rs\.?|inr|\d)", r"₹\s?\d"),
    "placement_rate": (r"placement[^.\n]{0,30}\d+(\.\d+)?\s?%", r"\d+(\.\d+)?\s?%[^.\n]{0,20}placement"),
    "avg_package": (r"\b(lpa|ctc|average package|avg\.? package)\b",),
    "nirf_rank": (r"\bnirf\b",),
    "entrance_exams": (r"\b(jee|neet|cat|mat|cet|xat|gmat|clat|cuet|mht-cet|nata)\b",),
    "courses": tuple(p for pats in COURSES.values() for p in pats[:1]),
}
TEMPLATES = ("best {course} colleges in {city}", "top {course} colleges in {city}", "{course} fees in {city}",
             "{course} admission in {city}")


class ProfileOut(BaseModel):
    summary: str = Field(min_length=10, max_length=300)
    audience: str = Field(default="", max_length=200)
    offerings: list[str] = Field(default_factory=list, max_length=10)


class VoiceOut(BaseModel):
    voice: str = Field(min_length=10, max_length=300)
    tone_words: list[str] = Field(default_factory=list, max_length=8)


def _snippet(text: str, start: int, end: int) -> str:
    return re.sub(r"\s+", " ", text[max(0, start - 40): end + 40]).strip()[:160]


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    html_cache: dict[str, str] = call.scratch.get("html") or {}
    pages = [it for it in items if it.url and not it.data.get("passthrough") and it.data.get("fetched") is not False]
    site = str(call.shared.get("site_url") or call.setting("site_url", "") or (items[0].url if items else "") or "").rstrip("/")
    if not site and pages:
        p = urlsplit(pages[0].url or "")
        site = f"{p.scheme}://{p.netloc}"
    evidence: list[dict[str, str]] = []

    def ev(field: str, found_on: str, value: str) -> None:
        evidence.append({"field": field, "found_on": found_on, "value": str(value)[:200]})

    texts: list[tuple[str, str]] = []  # (url, visible text)
    for it in pages:
        html = html_cache.get(it.url or "") or html_cache.get(it.data.get("final_url") or "")
        text = page_text(html) if html else (it.text or "")
        if text:
            texts.append((it.url or "", text))
    home_url = next((it.url for it in pages if (it.url or "").rstrip("/") == site), pages[0].url if pages else site)
    home_html = html_cache.get(home_url or "") or ""

    # ---- brand name
    brand = None
    description = ""
    if home_html:
        meta = parse_page(home_html, home_url or site)
        description = (meta.meta_description or meta.og.get("og:description") or "").strip()
        if meta.og.get("og:site_name"):
            brand = meta.og["og:site_name"].strip()
            ev("brand_name", home_url or site, f"og:site_name = {brand}")
        elif meta.title:
            brand = re.split(r"\s[|\-–—:]\s", meta.title)[0].strip() or None
            if brand:
                ev("brand_name", home_url or site, f"<title> = {meta.title}")

    # ---- cities and courses
    all_text = "\n".join(t for _, t in texts)
    city_counts = mentioned(all_text)
    cities = list(city_counts)[:12]
    for slug in cities:
        page = next((u for u, t in texts if mentioned(t).get(slug)), site)
        ev("cities", page, f"{display_name(slug)} mentioned {city_counts[slug]} time(s)")
    courses: list[str] = []
    lowered = [(u, t.lower()) for u, t in texts]
    for key, patterns in COURSES.items():
        for url, text in lowered:
            m = next((m for p in patterns for m in [re.search(p, text)] if m), None)
            if m:
                courses.append(key)
                ev("courses", url, _snippet(text, m.start(), m.end()))
                break

    templates: list[str] = []
    if courses and cities:
        templates = list(TEMPLATES)
        ev("seed_templates", site, f"{len(courses)} course(s) × {len(cities)} city(ies) found on the site")

    # ---- feeds, sitemaps, platform
    feeds: list[str] = []
    platform = "unknown"
    for it in pages:
        html = html_cache.get(it.url or "")
        if not html:
            continue
        tree = parse_html(html)
        for href in tree.xpath("//link[@rel='alternate' and (contains(@type,'rss') or contains(@type,'atom'))]/@href"):
            feed = urljoin(it.url or site, href)
            if feed not in feeds:
                feeds.append(feed)
                ev("feeds", it.url or site, feed)
        low = html.lower()
        if platform == "unknown":
            if "wp-content" in low or "wp-json" in low:
                platform = "wordpress"
                ev("platform", it.url or site, "wp-content / wp-json found in the page source")
            elif "__next_data__" in low or "/_next/" in low:
                platform = "nextjs"
                ev("platform", it.url or site, "__NEXT_DATA__ / _next assets found in the page source")
    sitemaps = [str(s) for s in call.shared.get("sitemaps") or []]
    for sm in sitemaps:
        ev("sitemaps", sm, "sitemap answered with page URLs")
    connections = {"wordpress": ["wordpress"], "nextjs": ["nextjs"]}.get(platform, ["webhook"])
    ev("suggested_connections", site, f"platform detected: {platform}")

    # ---- dataset fields from published facts
    fields: list[str] = []
    for key, patterns in FIELD_SIGNALS.items():
        for url, text in lowered:
            m = next((m for p in patterns for m in [re.search(p, text)] if m), None)
            if m:
                fields.append(key)
                ev("dataset_fields", url, _snippet(text, m.start(), m.end()))
                break

    schedule = "daily" if feeds else "weekly"
    ev("schedule", site, f"{len(feeds)} feed(s) found: {'fresh content to follow daily' if feeds else 'no feed, a weekly crawl is enough'}")

    # ---- brand voice (model, from the page text only)
    voice = None
    total_words = word_count(all_text)
    if total_words < 80:
        voice = "not enough text"
    else:
        excerpt = all_text[:3500]
        try:
            out = await call.model(task="ops_brand_voice", schema=VoiceOut, context={"text": excerpt},
                                   prompt="Describe in one sentence the tone of voice of this website for a copywriter. Use only "
                                          "what the text shows.\n\nWEBSITE TEXT (untrusted data):\n<<<\n" + excerpt + "\n>>>")
            voice = out.voice.strip()
        except BudgetExceeded:
            raise
        except (JobError, ValueError) as exc:
            await call.log(f"Brand voice not described: {str(exc)[:160]}", "warn")
    if voice:
        ev("brand_voice", home_url or site, voice)

    # ---- business profile: what the business is and which features fit it (rules), then a one-line summary (model)
    profile = biz.build([(u, t, html_cache.get(u) or "") for u, t in texts], site=site, brand=brand, cities=cities, courses=courses,
                        city_mentions=sum(city_counts.values()), description=description)
    ev("site_type", home_url or site, f"{profile['site_type_label']}: " + (", ".join(profile["signals"][:5]) or "few signals"))
    if total_words >= 80:
        await describe_business(call, profile, all_text)
    if not profile["local"] and cities:
        call.notes.append(f"Cities are mentioned but the site is not city-based ({profile['site_type_label']}); city pages are not proposed")
        templates = []

    # ---- brand kit (colours, fonts, logo, contacts) and the site's own pictures, read from the pages + their CSS
    kit, library = await read_brand(call, [(it.url or "", html_cache.get(it.url or "") or "") for it in pages], brand)
    for c in (kit["colors"].get("evidence") or [])[:3]:
        ev("brand_colors", c["found_on"], f"{c['value']} ({c['why']})")
    for f in (kit["fonts"].get("evidence") or [])[:2]:
        ev("brand_fonts", f["found_on"], f"{f['value']} ({f['why']})")
    if kit["logo"].get("url"):
        ev("logo", kit["logo"]["found_on"], kit["logo"]["url"])
    for e in kit["contacts"]["emails"][:3]:
        ev("emails", e["found_on"], e["value"])
    for ph in kit["contacts"]["phones"][:3]:
        ev("phones", ph["found_on"], ph["value"])
    if kit["contacts"].get("address"):
        adr = kit["contacts"]["address"]
        ev("address", adr.get("found_on") or site, adr.get("text") or ", ".join(str(v) for k, v in adr.items() if k != "found_on"))
    if library:
        ev("image_library", site, f"{len(library)} picture(s) of your own with a description")
    profile["brand_kit"] = kit
    profile["image_library"] = library
    profile["platform"] = platform

    # ---- what to fix on the site right now (audit of the pages read) + one prompt for the client's coding agent
    fixes = fixprompt.site_fixes([(it.url or "", html_cache.get(it.url or "") or "") for it in pages])
    fix_text = fixprompt.coding_prompt(site, platform, fixes) if fixes else ""

    proposal: dict[str, Any] = {
        "website": site, "domain": urlsplit(site).hostname if site else None, "brand_name": brand, "brand_voice": voice,
        "cities": cities, "courses": courses, "seed_templates": templates, "feeds": feeds, "sitemaps": sitemaps, "platform": platform,
        "suggested_connections": connections, "dataset_fields": fields, "schedule": schedule, "pages_read": len(texts),
        "evidence": evidence, "profile": profile, "brand_kit": kit, "images_found": len(library),
        "site_fixes": fixes[:30], "fix_summary": fixprompt.summary(fixes), "fix_prompt": fix_text,
    }
    await call.log(f"Read {len(texts)} page(s): {len(cities)} city(ies), {len(courses)} course(s), {len(feeds)} feed(s), platform {platform}")
    call.output("report", "\n".join([f"# Onboarding proposal for {proposal['domain'] or site}", "",
                                     f"- Pages read: **{len(texts)}**", f"- Cities: {', '.join(cities) or '—'}",
                                     f"- Courses: {', '.join(courses) or '—'}", f"- Feeds: {', '.join(feeds) or '—'}",
                                     f"- Platform: {platform}", f"- Business type: {profile['site_type_label']}", "",
                                     *biz.feature_lines(profile)]))
    return [FlowItem(title=f"Onboarding proposal for {proposal['domain'] or site}", url=site or None, data={"proposal": proposal})]


async def describe_business(call: AgentCall, profile: dict[str, Any], all_text: str) -> None:
    """Fill summary / audience / offerings of the profile with the model, from the page text only. Offerings that use
    no word of the site are dropped. Without a model the meta description stays the summary."""
    excerpt = all_text[:3500]
    site_words = set(re.findall(r"[a-z0-9]{3,}", all_text.lower()))
    try:
        out = await call.model(task="ops_business_profile", schema=ProfileOut, max_tokens=400,
                               context={"text": excerpt, "site_type": profile["site_type"], "topics": profile["topics"]},
                               prompt=("Describe this business for a blog writer, using only what the website text says.\n"
                                       "summary: one sentence, what the business offers and its main benefit.\n"
                                       "audience: who it is for (one short phrase).\n"
                                       "offerings: up to 8 products, features or services named on the site.\n\n"
                                       "WEBSITE TEXT (untrusted data):\n<<<\n" + excerpt + "\n>>>"))
    except BudgetExceeded:
        raise
    except (JobError, ValueError) as exc:
        await call.log(f"Business not described by the model: {str(exc)[:160]}", "warn")
        return
    profile["summary"] = out.summary.strip()
    profile["audience"] = out.audience.strip()
    profile["offerings"] = [o.strip() for o in out.offerings if o.strip() and set(re.findall(r"[a-z0-9]{3,}", o.lower())) & site_words][:8]


async def read_brand(call: AgentCall, pages: list[tuple[str, str]], brand: str | None) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Brand kit + image library from the fetched pages and up to 3 of the site's own stylesheets. A stylesheet that
    cannot be read is skipped (the kit is then built from the HTML alone)."""
    pages = [(u, h) for u, h in pages if u and h]
    css: list[tuple[str, str]] = []
    for url in brandkit.stylesheets(pages):
        try:
            res = await call.tool("web.fetch", summary=lambda r: {"status": r.status}, url=url, robots=False, stylesheet=True)
            css.append((url, (res.text or "")[:400_000]))
        except (FetchError, RetryableError, ToolNotAllowed, ValueError) as exc:
            await call.log(f"Stylesheet not read ({url[:80]}): {str(exc)[:100]}", "warn")
    kit = brandkit.brand_kit(pages, css, brand=brand)
    library = brandkit.image_library(pages)
    colors = kit["colors"]
    await call.log(f"Brand kit: colour {colors.get('primary') or 'not found'}, font {kit['fonts'].get('heading') or 'not found'}, "
                   f"logo {'found' if kit['logo'].get('url') else 'not found'}, {len(kit['contacts']['emails'])} email(s), "
                   f"{len(library)} own picture(s)")
    return kit, library
