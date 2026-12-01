"""topic_rank: ranks candidate sources for blog topics by freshness × fit × evidence (deterministic) and drops
candidates that duplicate something the workspace already has (title similarity against `content.list`).

Plan items (pages from the Keyword & Locale Engine: data.plan_item, or data.cluster_id without a URL) pass through
unchanged so the Topic Finder can attach the ranked sources to them."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem
from aentazo.platform.kinds.common import parse_dt
from aentazo.services.canonical import canonicalize
from aentazo.services.dedupe import are_duplicates
from aentazo.services.text import content_tokens, numbers_in


def is_plan_item(it: FlowItem) -> bool:
    return bool(it.data.get("plan_item")) or (bool(it.data.get("cluster_id")) and not it.url and not it.data.get("for_cluster"))


def plan_keywords(it: FlowItem) -> list[str]:
    kws = [str(k) for k in it.data.get("keywords") or [] if k]
    if it.data.get("keyword"):
        kws.insert(0, str(it.data["keyword"]))
    return list(dict.fromkeys(kws or [it.title]))


def freshness(published_at: str | None, now: datetime) -> float:
    dt = parse_dt(published_at)
    if dt is None:
        return 0.5
    age_days = max(0.0, (now - dt).total_seconds() / 86400)
    return round(max(0.0, 1.0 - age_days / 90.0), 3)


def fit(text: str, keywords: list[str]) -> float:
    toks = set(content_tokens(text))
    best = 0.0
    for kw in keywords:
        kt = set(content_tokens(kw))
        if kt:
            best = max(best, len(kt & toks) / len(kt))
    return round(best, 3)


def evidence_score(text: str) -> tuple[float, int]:
    n = len(numbers_in(text))
    return round(min(1.0, n / 5.0), 3), n


def score_source(it: FlowItem, keywords: list[str], now: datetime) -> dict[str, Any]:
    body = f"{it.title}\n{it.summary or ''}\n{(it.text or '')[:4000]}"
    fr = freshness(it.published_at, now)
    fi = fit(body, keywords) if keywords else 0.5
    ev, n = evidence_score(it.text or it.summary or "")
    return {"score": int(round(100 * (0.35 * fr + 0.40 * fi + 0.25 * ev))), "freshness": fr, "fit": fi, "evidence_count": n}


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    plans = [it for it in items if is_plan_item(it)]
    sources = [it for it in items if not is_plan_item(it) and it.url]
    now = datetime.now(UTC)
    published = await call.tool("content.list", summary=lambda r: {"items": len(r)}, limit=500)
    titles = [(c["id"], str(c.get("title") or "")) for c in published or [] if c.get("title")]

    kept: dict[str, FlowItem] = {}
    dropped_dup = dropped_low = 0
    min_score = int(call.setting("min_score", 0))
    for it in sources:
        target = [str(it.data["for_keyword"])] if it.data.get("for_keyword") else [k for p in plans for k in plan_keywords(p)][:50]
        it.data.update(score_source(it, target, now))
        dup = next(((cid, t) for cid, t in titles if are_duplicates(it.title, t)), None)
        if dup is not None:
            it.data["duplicate_of"] = {"id": dup[0], "title": dup[1]}
            dropped_dup += 1
            continue
        if it.data["score"] < min_score:
            dropped_low += 1
            continue
        key = canonicalize(it.url) if it.url else it.id
        other = kept.get(key) or next((k for k in kept.values() if are_duplicates(k.title, it.title)), None)
        if other is not None:
            if other.data.get("score", 0) >= it.data["score"]:
                continue
            kept.pop(canonicalize(other.url) if other.url else other.id, None)
        kept[key] = it
    ranked = sorted(kept.values(), key=lambda x: (-int(x.data.get("score") or 0), x.title))[: int(call.setting("max_topics", 30))]
    await call.log(f"{len(ranked)} source(s) ranked; {dropped_dup} already covered by your content, {dropped_low} below the minimum score")
    for p in plans:
        p.data["plan_item"] = True
    return [*plans, *ranked]
