"""content_monitor (SEO Room): the daily "what is good, what is bad" check of the posts the room published.

Re-reads every post published in the last `days` days at its live URL and runs the on-page SEO checks (status, title,
meta description, H1, canonical, Open Graph, structured data, thin content) plus a `noindex` check. Output: one
report item (markdown) with a score, the problems per post and the posts that are fine, ready for a Report or an
alert step. Nothing is changed on the client's site."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import select

from app.core.db import session_factory, utcnow
from app.models import ContentItem
from app.platform.agents.common import fetch
from app.platform.agents.site_auditor import CHECKS
from app.platform.flow import FlowItem
from app.platform.tools import invoke

NOINDEX = ("noindex",)


def _live_urls(c: ContentItem) -> list[str]:
    return list(dict.fromkeys(p.get("url") for p in c.publications or [] if p.get("status") == "published" and p.get("url")))


async def run(ctx, cfg: dict[str, Any], items: list[FlowItem]) -> list[FlowItem]:
    since = utcnow() - timedelta(days=int(cfg.get("days", 30)))
    limit = int(cfg.get("max_pages", 50))
    async with session_factory()() as db:
        rows = (await db.execute(select(ContentItem).where(
            ContentItem.tenant_id == ctx.tenant.id, ContentItem.status == "published", ContentItem.published_at >= since)
            .order_by(ContentItem.published_at.desc()))).scalars().all()
    targets = [(c.title, url) for c in rows for url in _live_urls(c)][:limit]
    targets += [(it.title, it.url) for it in items if it.url][: max(0, limit - len(targets))]
    if not targets:
        await ctx.log("No published posts with a live URL in this period")
        return [FlowItem(title="Published content check: nothing to check", summary="No published posts with a live URL yet",
                         data={"pages": [], "score": None})]

    pages: list[dict[str, Any]] = []
    for title, url in targets:
        await ctx.check_cancel()
        res = await fetch(ctx, url)
        if res is None:
            pages.append({"title": title, "url": url, "status": 0, "issues": ["broken"]})
            continue
        page = await invoke(ctx, "seo.analyze", summary=lambda r: {"issues": len(r["issues"])}, html=res.text, url=res.final_url or url,
                            status=res.status)
        robots = {k.lower(): v for k, v in (res.headers or {}).items()}.get("x-robots-tag", "").lower()
        if any(n in robots for n in NOINDEX) or 'name="robots" content="noindex' in res.text.lower().replace("'", '"'):
            page["issues"].append("noindex")
        pages.append({"title": title, "url": url, "status": page["status"], "issues": page["issues"], "words": page.get("words")})

    labels = {**{k: v[0] for k, v in CHECKS.items()}, "noindex": "Blocked from Google (noindex)"}
    severe = {"broken", "noindex", "missing_title"}
    good = [p for p in pages if not p["issues"]]
    bad = [p for p in pages if p["issues"]]
    score = round(100 * (len(good) + 0.5 * sum(1 for p in bad if not severe & set(p["issues"]))) / len(pages))
    lines = [f"# Published content check — {utcnow():%d %b %Y}", "",
             f"{len(pages)} post(s) checked · {len(good)} fine · {len(bad)} need attention · score {score}/100", ""]
    if bad:
        lines += ["## Needs attention", ""]
        for p in sorted(bad, key=lambda p: -len(severe & set(p["issues"]))):
            lines.append(f"- **{p['title'][:90]}** — {', '.join(labels.get(i, i) for i in p['issues'])}  \n  {p['url']}")
        lines.append("")
    if good:
        lines += ["## Looking good", ""] + [f"- {p['title'][:90]} — {p['url']}" for p in good] + [""]
    report = "\n".join(lines).strip()
    ctx.outputs["report"] = report
    await ctx.log(f"Checked {len(pages)} published post(s): {len(good)} fine, {len(bad)} need attention")
    return [FlowItem(title=f"Published content check: {len(bad)} of {len(pages)} need attention", text=report, formats={"article": report},
                     summary=f"{len(pages)} posts checked, {len(good)} fine, {len(bad)} need attention, score {score}/100",
                     data={"pages": pages, "score": score, "good": len(good), "bad": len(bad)})]
