"""internal_linker (SEO Room): link each new article to the client's other pages, the way an SEO editor does by hand.

Link targets, best first:
 1. "Key pages" you list (service pages, money pages): {url, anchors: ["dental implants", "implant dentist"]}.
 2. Articles this workspace has already published (their live URL), anchored on their title keywords and tags.

For each article the linker finds a natural place in the text for each target: the first plain-text mention of one of its
anchor phrases, outside headings, existing links, code and the first paragraph. It never invents a sentence, never links
the same page twice, never links the article to itself and stops at `max_links`. Existing text is only wrapped in a markdown
link, so the article's meaning cannot change. No model is used. The links added are listed in `data.internal_links`."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import select

from app.core.db import session_factory
from app.models import ContentItem
from app.platform.content import sync_content
from app.platform.flow import FlowItem

STOP = {"the", "a", "an", "of", "for", "to", "in", "on", "and", "or", "how", "what", "why", "is", "are", "your", "with", "best", "guide"}
LINK_OR_CODE = re.compile(r"(\[[^\]]*\]\([^)]*\)|`[^`]*`|<[^>]+>|https?://\S+)")


def _norm_url(u: str) -> str:
    p = urlsplit(u)
    return f"{(p.hostname or '').removeprefix('www.')}{p.path.rstrip('/')}".lower()


def anchors_for(title: str, tags: list[str]) -> list[str]:
    """Phrases a page may be linked from: its tags and the title minus filler, longest first (specific beats generic)."""
    cands = [t.strip() for t in tags if len(t.split()) >= 2]
    words = [w for w in re.findall(r"[\w'-]+", title) if w.lower() not in STOP]
    for n in (4, 3, 2):
        cands += [" ".join(words[i:i + n]) for i in range(0, max(0, len(words) - n + 1))]
    out, seen = [], set()
    for c in sorted(cands, key=lambda x: -len(x)):
        if c.lower() not in seen and len(c) >= 6:
            seen.add(c.lower())
            out.append(c)
    return out


def link_phrase(body: str, phrase: str, url: str) -> str | None:
    """Wrap the first usable mention of `phrase` in a markdown link, or return None if there is no safe place."""
    pattern = re.compile(rf"(?<![\w-]){re.escape(phrase)}(?![\w-])", re.I)
    paragraphs = body.split("\n\n")
    for i, para in enumerate(paragraphs):
        if i == 0 or para.lstrip().startswith(("#", ">", "|", "```", "*Source")):  # not the intro, headings, quotes, tables
            continue
        # split around things that must not be touched (links, code, html, urls); only plain segments are searched
        parts = LINK_OR_CODE.split(para)
        for j in range(0, len(parts), 2):
            m = pattern.search(parts[j])
            if m:
                parts[j] = f"{parts[j][:m.start()]}[{m.group(0)}]({url}){parts[j][m.end():]}"
                paragraphs[i] = "".join(parts)
                return "\n\n".join(paragraphs)
    return None


async def run(ctx, cfg: dict[str, Any], items: list[FlowItem]) -> list[FlowItem]:
    max_links = max(1, min(int(cfg.get("max_links", 5)), 15))
    targets: list[dict[str, Any]] = []
    import json

    raw = cfg.get("key_pages") or []
    for page in json.loads(raw) if isinstance(raw, str) else raw:
        if isinstance(page, dict) and page.get("url"):
            targets.append({"url": page["url"], "anchors": [a for a in page.get("anchors", []) if a], "title": page.get("title") or page["url"], "key": True})
    async with session_factory()() as db:
        rows = (await db.execute(select(ContentItem).where(ContentItem.tenant_id == ctx.tenant.id, ContentItem.status == "published")
                                 .order_by(ContentItem.published_at.desc()).limit(200))).scalars().all()
    for c in rows:
        url = next((p.get("url") for p in c.publications or [] if p.get("status") == "published" and p.get("url")), None)
        if url:
            targets.append({"url": url, "anchors": anchors_for(c.title, list(c.tags or [])), "title": c.title, "key": False, "content_id": str(c.id)})
    if not targets:
        await ctx.log("Nothing to link to yet: no key pages listed and no published articles. Links appear once articles are live.")
        return items

    total = 0
    for item in items:
        fmt = next((f for f in ("blog_post", "article") if item.formats.get(f)), None)
        if not fmt:
            continue
        body, added, used = item.formats[fmt], [], set()
        own = {_norm_url(item.url or "")} if item.url else set()
        existing = {_norm_url(u) for u in re.findall(r"\]\((https?://[^)\s]+)\)", body)}
        for t in sorted(targets, key=lambda t: not t["key"]):  # key pages first
            if len(added) >= max_links:
                break
            key = _norm_url(t["url"])
            if key in own or key in used or key in existing or (item.content_id and t.get("content_id") == item.content_id):
                continue
            for phrase in t["anchors"]:
                linked = link_phrase(body, phrase, t["url"])
                if linked:
                    body, used = linked, used | {key}
                    added.append({"anchor": phrase, "url": t["url"], "title": t["title"]})
                    break
        if added:
            item.formats[fmt] = body
            item.data["internal_links"] = added
            total += len(added)
            await sync_content(ctx, item)
            await ctx.log(f"'{item.title[:60]}': {len(added)} internal link(s): " + ", ".join(f"{a['anchor']} → {a['url']}" for a in added))
        else:
            await ctx.log(f"'{item.title[:60]}': no natural place for an internal link")
    await ctx.log(f"Added {total} internal link(s) to {len(items)} article(s)")
    return items
