"""Topic / Blog Finder (@self step): attaches the ranked live sources (rss_read → url_collect → html_extract →
topic_rank) to each planned page and emits ONE topic per page, each backed by at least one live source URL.
Topics that would duplicate a published slug are dropped. Without plan items (topic finder run on its own), the best
sources become topics directly."""

from __future__ import annotations

from typing import Any

from aentazo.harness.context import AgentCall
from aentazo.subagents.plan.topic_rank import fit, is_plan_item, plan_keywords
from aentazo.platform.flow import FlowItem
from aentazo.services.slug import slugify
from aentazo.services.text import content_tokens

SOURCE_TEXT_CAP = 3000
TOPIC_TEXT_CAP = 12000


def source_of(it: FlowItem) -> dict[str, Any]:
    return {"url": it.url, "title": it.title, "published_at": it.published_at, "publisher": it.source_name,
            "text": (it.text or it.summary or "")[:SOURCE_TEXT_CAP], "score": int(it.data.get("score") or 0)}


def headline(keyword: str, top: FlowItem | None) -> str:
    kw = keyword.strip()
    base = kw[:1].upper() + kw[1:]
    if top is not None and top.title:
        return f"{base}: {top.title}"[:140]
    return base[:140]


WEB_MIN_FIT = 0.6  # more than half of the topic words (2 of 2, 2 of 3, 3 of 4)


def brand_tokens(domain: str | None) -> set[str]:
    """'www.layerflow.dev' → {'layerflow'}: the client's own name, which says nothing about a web page's subject."""
    host = (domain or "").lower().removeprefix("www.")
    return set(content_tokens(host.split(".")[0])) if host else set()


def matches(plan: FlowItem, src: FlowItem, brand: set[str] | None = None) -> float:
    if plan.data.get("cluster_id") and src.data.get("for_cluster") == plan.data.get("cluster_id"):
        return 1.0
    kws = plan_keywords(plan)
    if src.data.get("web"):
        # A whole-web result is not trusted just because it answered the search (a brand query also finds other
        # companies with a similar name): more than half of the topic's own words, the client's brand left out, must be
        # on the page.
        words = [" ".join(t for t in content_tokens(k) if t not in (brand or set())) for k in kws]
        score = fit(f"{src.title} {(src.text or '')[:3000]}", [w for w in words if w] or kws)
        return score if score >= WEB_MIN_FIT else 0.0
    if src.data.get("for_keyword") and str(src.data["for_keyword"]).lower() in {k.lower() for k in kws}:
        return 1.0
    return fit(f"{src.title} {(src.text or '')[:3000]}", kws)


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    plans = [it for it in items if is_plan_item(it)]
    sources = sorted([it for it in items if not is_plan_item(it) and it.url],
                     key=lambda s: (-int(s.data.get("score") or 0), s.title))
    per_topic = int(call.setting("sources_per_topic", 3))
    min_fit = float(call.setting("min_fit", 0.3))
    published = await call.tool("content.list", summary=lambda r: {"items": len(r)}, limit=1000)
    # Published slugs go through slugify too: it drops stopwords and dates, so "best-btech-colleges-in-pune" (a slug
    # made elsewhere) and slugify("best btech colleges in pune") compare equal.
    taken = {slugify(str(c.get("slug"))) for c in published or [] if c.get("slug")}

    out: list[FlowItem] = []
    used: set[str] = set()
    brand = brand_tokens(call.workspace_domain or call.site_url().split("//")[-1])
    if plans:
        for plan in plans:
            ranked = sorted(((matches(plan, s, brand), s) for s in sources if s.url not in used), key=lambda t: (-t[0], -int(t[1].data.get("score") or 0)))
            chosen = [s for score, s in ranked if score >= min_fit][:per_topic]
            keyword = str(plan.data.get("keyword") or plan.title)
            if not chosen:
                await call.log(f"No live source found for '{keyword}'; topic skipped this run", "warn")
                continue
            if slugify(keyword) in taken:
                await call.log(f"'{keyword}' is already published (slug {slugify(keyword)}); skipped", "warn")
                continue
            for s in chosen:
                used.add(s.url or "")
            out.append(_topic(plan.data, keyword, chosen))
    else:
        for s in sources[: int(call.setting("topics_per_run", 5))]:
            keyword = str(s.data.get("for_keyword") or s.title)
            if slugify(s.title) in taken:
                continue
            out.append(_topic({"keyword": keyword, "keywords": [keyword]}, keyword, [s]))
    limit = int(call.setting("topics_per_run", 5))
    out = out[:limit]
    call.shared["topics"] = [{"title": t.title, "keyword": t.data["keyword"], "sources": len(t.data["sources"]), "score": t.data["score"]}
                             for t in out]
    await call.log(f"{len(out)} topic(s) with live sources from {len(sources)} ranked source(s)")
    return out


def _topic(plan_data: dict[str, Any], keyword: str, chosen: list[FlowItem]) -> FlowItem:
    top = chosen[0]
    srcs = [source_of(s) for s in chosen]
    text = "\n\n".join(f"Source {i}: {s['title']} ({s['url']})\n{s['text']}" for i, s in enumerate(srcs, 1))[:TOPIC_TEXT_CAP]
    data = {k: plan_data.get(k) for k in ("keywords", "city", "course", "cluster_id", "target_url", "canonical", "parent_url", "local_data",
                                          "local_records", "intent", "page_type", "priority") if plan_data.get(k) is not None}
    data.update({"keyword": keyword, "keywords": list(plan_data.get("keywords") or [keyword]), "sources": srcs,
                 "score": max(s["score"] for s in srcs), "evidence_count": sum(int(s.data.get("evidence_count") or 0) for s in chosen)})
    data.setdefault("page_type", "blog")
    return FlowItem(title=headline(keyword, top), text=text, url=top.url, summary=top.summary, source_name=top.source_name,
                    published_at=top.published_at, image_url=top.image_url, data=data)
