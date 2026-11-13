"""web_scraper: pages / RSS / sitemaps / JSON endpoints -> items. CSS selectors for predictable layouts,
AI extraction for messy ones. Everything goes through the shared Fetcher (SSRF guard, robots.txt for pages,
per-domain rate limit, size cap)."""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import urljoin, urlsplit

from app.platform.extract import (
    ai_fields,
    css_fields,
    page_text,
    page_title,
    parse_html,
    select,
    select_value,
)
from app.platform.flow import FlowItem
from app.platform.kinds.common import fetch, read_article, recent
from app.services.canonical import canonicalize, publisher_from_url
from app.services.feeds import FeedParseError, parse_rss, strip_html
from app.services.htmlmeta import parse_sitemap
from app.services.text import normalize_space, truncate_words


def _looks_like_feed(text: str) -> bool:
    head = text.lstrip()[:400].lower()
    return head.startswith("<?xml") and ("<rss" in head or "<feed" in head) or head.startswith(("<rss", "<feed"))


def _json_items(data: Any) -> list[dict[str, Any]]:
    if isinstance(data, list):
        return [d for d in data if isinstance(d, dict)]
    if isinstance(data, dict):
        for key in ("items", "data", "results", "articles", "posts", "entries", "records"):
            if isinstance(data.get(key), list):
                return [d for d in data[key] if isinstance(d, dict)]
        lists = [v for v in data.values() if isinstance(v, list) and v and isinstance(v[0], dict)]
        if lists:
            return lists[0]
    return []


def _dig(d: dict[str, Any], path: str) -> Any:
    cur: Any = d
    for part in path.split("."):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(part)
    return cur


def _first(d: dict[str, Any], keys: tuple[str, ...]) -> Any:
    return next((d[k] for k in keys if d.get(k)), None)


async def _from_feed(text: str, src_url: str) -> list[FlowItem]:
    return [
        FlowItem(
            title=r.title,
            url=r.url,
            summary=r.summary or None,
            text=r.summary or "",
            source_name=r.publisher,
            published_at=r.published_at.isoformat() if r.published_at else None,
            image_url=r.image_url,
        )
        for r in parse_rss(text)
    ]


def _from_json(text: str, src_url: str, fields: list[dict[str, Any]]) -> list[FlowItem]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{src_url} did not return JSON") from exc
    out = []
    for d in _json_items(data):
        title = _first(d, ("title", "name", "headline", "label"))
        if not title:
            continue
        url = _first(d, ("url", "link", "href", "permalink"))
        body = _first(d, ("text", "content", "body", "description", "summary", "excerpt"))
        out.append(
            FlowItem(
                title=strip_html(str(title))[:300],
                url=urljoin(src_url, str(url)) if url else None,
                text=strip_html(body) if isinstance(body, str) else "",
                summary=truncate_words(strip_html(body), 300) if isinstance(body, str) else None,
                published_at=str(_first(d, ("published_at", "date", "pubDate", "created_at")) or "") or None,
                image_url=_first(d, ("image", "image_url", "thumbnail")) if isinstance(_first(d, ("image", "image_url", "thumbnail")), str) else None,
                source_name=publisher_from_url(src_url),
                data={f["key"]: _dig(d, f.get("selector") or f["key"]) for f in fields},
            )
        )
    return out


def _from_listing(html: str, base_url: str, cfg: dict[str, Any]) -> list[FlowItem]:
    tree = parse_html(html)
    out = []
    for el in select(tree, cfg["item_selector"]):
        link = select_value(el, (cfg.get("link_selector") or "a[href]") + "@href", base_url)
        if not link and el.tag == "a":
            link = urljoin(base_url, el.get("href") or "")
        link_el = select(el, cfg.get("link_selector") or "a[href]")
        title = normalize_space(link_el[0].text_content()) if link_el else normalize_space(el.text_content())[:200]
        if not title:
            continue
        out.append(
            FlowItem(
                title=title[:300],
                url=link or None,
                text=normalize_space(el.text_content()),
                source_name=publisher_from_url(base_url),
                data=css_fields(el, cfg.get("extract_fields") or [], base_url),
            )
        )
    return out


async def run(ctx, cfg: dict[str, Any], items: list[FlowItem]) -> list[FlowItem]:
    fields = cfg.get("extract_fields") or []
    mode = cfg.get("mode", "auto")
    max_items = int(cfg["max_items"])
    collected: list[FlowItem] = []
    for src in cfg.get("sources") or []:
        await ctx.check_cancel()
        url, stype = src["url"], src.get("type", "html")
        # Feeds and sitemaps are published for machines; robots.txt governs pages and JSON endpoints.
        res = await fetch(ctx, url, robots=stype in ("html", "json"))
        if res is None:
            continue
        base = res.final_url or url
        try:
            if stype == "rss" or (stype == "html" and _looks_like_feed(res.text)):
                found = await _from_feed(res.text, base)
            elif stype == "sitemap":
                urls, children = parse_sitemap(res.text)
                if not urls and children:
                    await ctx.log(f"{url} is a sitemap index; reading {children[0]}")
                    child = await fetch(ctx, children[0], robots=False)
                    urls = parse_sitemap(child.text)[0] if child else []
                found = [FlowItem(title=u, url=u, source_name=publisher_from_url(u)) for u in urls[: max_items * 2]]
            elif stype == "json":
                found = _from_json(res.text, base, fields)
            elif mode == "css" and cfg.get("item_selector"):
                found = _from_listing(res.text, base, cfg)
            else:
                tree = parse_html(res.text)
                found = [FlowItem(title=page_title(tree) or base, url=base, text=page_text(res.text),
                                  source_name=publisher_from_url(base))]
                if mode == "css":
                    found[0].data = css_fields(tree, fields, base)
        except FeedParseError as exc:
            await ctx.log(f"{url}: {exc}", "warn")
            continue
        await ctx.log(f"{url}: {len(found)} item(s)")
        collected.extend(found)

    # De-duplicate by canonical URL (feeds syndicate the same story), apply recency, cap.
    seen: set[str] = {it.canonical_url for it in items if it.canonical_url}
    out: list[FlowItem] = []
    for it in collected:
        key = canonicalize(it.url) if it.url else it.title.lower()
        if key in seen or not recent(it, float(cfg.get("max_age_hours") or 0)):
            continue
        seen.add(key)
        out.append(it)
        if len(out) >= max_items:
            break

    if cfg.get("follow_links", True):
        for it in out:
            await ctx.check_cancel()
            if it.url and urlsplit(it.url).scheme in ("http", "https"):
                if mode == "css" and any(f.get("selector") for f in fields):
                    res = await fetch(ctx, it.url)
                    if res is not None:
                        detail = css_fields(parse_html(res.text), [f for f in fields if it.data.get(f["key"]) in (None, [], "")], res.final_url or it.url)
                        it.data.update({k: v for k, v in detail.items() if v not in (None, [], "")})
                await read_article(ctx, it)

    if mode == "ai" and fields:
        async def fill(it: FlowItem) -> FlowItem:
            it.data.update(await ai_fields(ctx, fields, title=it.title, text=it.text or it.summary or "", url=it.url))
            return it

        out = await ctx.for_each(out, fill, label="AI extraction")
    await ctx.log(f"Collected {len(out)} item(s) from {len(cfg.get('sources') or [])} source(s)")
    return [*items, *out]
