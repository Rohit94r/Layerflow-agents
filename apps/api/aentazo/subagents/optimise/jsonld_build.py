"""jsonld_build: schema.org JSON-LD for each item, from data the item really has:
  * blog / guide items (an article body)          → Article
  * listing / hub / city pages with local records  → CollectionPage (+ ItemList of the records)
  * items with data.faq ([{q, a}])                 → FAQPage
  * every item with a page URL                     → BreadcrumbList (home → hub → page)
  * crawled site pages without an article          → WebPage
Blocks are merged into data.seo.json_ld (same @type replaced, never duplicated)."""

from __future__ import annotations

from typing import Any

from aentazo.harness.context import AgentCall
from aentazo.seo import schema as sc
from aentazo.seo.cities import display_name
from aentazo.seo.locale import course_label
from aentazo.core.db import utcnow
from aentazo.platform.flow import FlowItem


def page_url(it: FlowItem) -> str | None:
    seo = it.data.get("seo") if isinstance(it.data.get("seo"), dict) else {}
    for u in (seo.get("canonical_url"), it.data.get("canonical"), it.data.get("target_url"), it.data.get("url")):
        if sc.is_url(u):
            return u
    return it.url if sc.is_url(it.url) and not it.formats else None


def crumbs(it: FlowItem, url: str, site: str) -> list[tuple[str, str]]:
    home = f"{site}/" if site else sc.crumbs_from_url(url)[0][1] if sc.crumbs_from_url(url) else ""
    if not home:
        return []
    out = [("Home", home)]
    course, city, ptype = it.data.get("course"), it.data.get("city"), it.data.get("page_type")
    parent = it.data.get("parent_url")
    if parent and sc.is_url(parent) and parent.rstrip("/") != home.rstrip("/"):
        if ptype == "guide" and course and city:
            out.append((f"{course_label(course)} colleges in {display_name(city)}", parent))
        elif course:
            out.append((f"{course_label(course)} colleges", parent))
        else:
            out.append(("Overview", parent))
    if url.rstrip("/") != home.rstrip("/"):
        out.append((it.title[:110] or "Page", url))
        return out
    return sc.crumbs_from_url(url)


def records_of(it: FlowItem) -> list[dict[str, Any]]:
    recs = [r for r in it.data.get("local_records") or [] if isinstance(r, dict)]
    return recs or ([it.data["local_data"]] if isinstance(it.data.get("local_data"), dict) and it.data["local_data"] else [])


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    site = call.site_url()
    brand = str(call.setting("brand_name", "") or call.workspace_name)
    logo = call.setting("logo_url", None)
    counts: dict[str, int] = {}
    for it in items:
        seo = it.data.get("seo") if isinstance(it.data.get("seo"), dict) else {}
        url = page_url(it)
        blocks: list[dict[str, Any]] = []
        is_article = bool(it.formats.get("article") or it.formats.get("blog_post")) or it.data.get("page_type") in ("blog", "guide")
        if is_article:
            images = [img.get("url") for img in it.data.get("images") or [] if isinstance(img, dict)] or ([it.image_url] if it.image_url else [])
            blocks.append(sc.article(headline=it.title, description=seo.get("meta_description") or it.summary, url=url, brand=brand,
                                     logo_url=logo, published=it.published_at or utcnow().isoformat(), images=images,
                                     keywords=list(seo.get("keywords") or [])[:8]))
        recs = records_of(it)
        if url and recs and it.data.get("page_type") in ("listing", "hub", "city"):
            entries = [(str(r.get("name") or r.get("key") or ""), r.get("website") or r.get("source_url")) for r in recs if r.get("name") or r.get("key")]
            blocks.append(sc.collection_page(name=seo.get("title_tag") or it.title, url=url,
                                             description=seo.get("meta_description") or it.summary, entries=entries))
        # FAQ from the item itself, or the one the blog outline planned (and the writer rendered on the page).
        faq_src = it.data.get("faq") if isinstance(it.data.get("faq"), list) else (it.data.get("outline") or {}).get("faq")
        faq = sc.faq_page(faq_src or [], url) if isinstance(faq_src, list) else None
        if faq:
            blocks.append(faq)
        if url:
            bc = sc.breadcrumb_list(crumbs(it, url, site))
            if bc:
                blocks.append(bc)
            if not is_article and not any(b.get("@type") == "CollectionPage" for b in blocks):
                blocks.append(sc.web_page(name=seo.get("title_tag") or it.title, url=url, description=seo.get("meta_description")))
        if not blocks:
            continue
        seo["json_ld"] = sc.merge(seo.get("json_ld"), blocks)
        it.data["seo"] = seo
        for b in blocks:
            counts[b["@type"]] = counts.get(b["@type"], 0) + 1
    await call.log("JSON-LD: " + (", ".join(f"{k} {v}" for k, v in sorted(counts.items())) or "nothing to describe (no page URLs)"))
    return items
