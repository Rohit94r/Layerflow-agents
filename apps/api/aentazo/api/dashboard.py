"""Home dashboard and "What we collected": one read of everything the workspace's rooms did, from real rows only.

GET /dashboard   counters for every feature (rooms, runs, blogs, keywords, city pages, audit, datasets, leads, pictures),
                 the SEO room at a glance (last / next post) and the latest blogs with their picture.
GET /collected   what the agents gathered, to look at: pictures (read from the client's website, used in blogs, found by
                 the image room) and scraped rows with the page they came from."""

from __future__ import annotations

import re
import uuid
from datetime import timedelta
from typing import Any
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from aentazo.core.db import utcnow
from aentazo.core.deps import Principal, current_principal, get_db
from aentazo.models import Agent, ContentItem, Dataset, DatasetRecord, Pipeline, PipelineRun, Tenant
from aentazo.platform.serializers import iso

router = APIRouter(tags=["dashboard"])

IMAGE_URL = re.compile(r"(?i)^https?://\S+\.(jpe?g|png|webp|gif|avif)(\?\S*)?$")
IMAGE_KEYS = ("image", "image_url", "thumbnail", "thumb_url", "photo", "picture", "og_image", "src")
TITLE_KEYS = ("title", "name", "keyword", "primary_keyword", "company", "headline", "alt", "city_name", "url")


def _host(url: str | None) -> str:
    return (urlsplit(url or "").hostname or "").removeprefix("www.")


def record_image(data: dict[str, Any]) -> str | None:
    for k in IMAGE_KEYS:
        v = data.get(k)
        if isinstance(v, str) and v.startswith("http"):
            return v
    for v in data.values():
        if isinstance(v, str) and IMAGE_URL.match(v):
            return v
    return None


def record_title(data: dict[str, Any], key: str) -> str:
    for k in TITLE_KEYS:
        v = data.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()[:200]
    return key[:200]


async def _rows_by_slug(db: AsyncSession, tenant_id: uuid.UUID) -> dict[str, int]:
    rows = (await db.execute(select(Dataset.slug, func.count(DatasetRecord.id)).join(DatasetRecord, DatasetRecord.dataset_id == Dataset.id, isouter=True)
                             .where(Dataset.tenant_id == tenant_id).group_by(Dataset.slug))).all()
    return {s: int(n) for s, n in rows}


@router.get("/dashboard")
async def dashboard(principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    from aentazo.api.teams import _article_change, _posting_schedule
    from aentazo.harness.registry import get_registry

    tid = principal.tenant_id
    now = utcnow()
    week = now - timedelta(days=7)

    async def n(stmt) -> int:
        return int((await db.execute(stmt)).scalar_one() or 0)

    reg = get_registry()
    agents = list((await db.execute(select(Agent).where(Agent.tenant_id == tid))).scalars())
    kinds = {a.kind for a in agents}
    rooms = [{"key": t.key, "name": t.name, "color": t.color, "active": any(k in kinds for k in t.agents)} for t in reg.teams.values()]

    runs_week = list((await db.execute(select(PipelineRun.status).where(PipelineRun.tenant_id == tid, PipelineRun.created_at >= week))).scalars())
    run_counts = {s: runs_week.count(s) for s in set(runs_week)}
    finished = run_counts.get("succeeded", 0) + run_counts.get("failed", 0)
    running = await n(select(func.count()).select_from(PipelineRun).where(PipelineRun.tenant_id == tid, PipelineRun.status.in_(("queued", "running"))))
    waiting = await n(select(func.count()).select_from(PipelineRun).where(PipelineRun.tenant_id == tid, PipelineRun.status == "awaiting_approval"))

    content = list((await db.execute(select(ContentItem).where(ContentItem.tenant_id == tid).order_by(ContentItem.created_at.desc()).limit(500))).scalars())
    posted = [c for c in content if c.published_at]
    blog_images = sum(len(c.images or []) for c in content)
    with_image = sum(1 for c in content if c.image_url or c.images)

    by_slug = await _rows_by_slug(db, tid)
    ds_count = len(by_slug)
    rows_total = sum(by_slug.values())
    rows_week = await n(select(func.count()).select_from(DatasetRecord).where(DatasetRecord.tenant_id == tid, DatasetRecord.updated_at >= week))

    tenant = await db.get(Tenant, tid)
    prof = ((tenant.settings or {}) if tenant else {}).get("business_profile") or {}
    library = [x for x in prof.get("image_library") or [] if isinstance(x, dict)]

    seo = reg.teams.get("seo")
    schedule = await _posting_schedule(db, tid, seo) if seo else None
    issues = 0
    aud = (await db.execute(select(Dataset).where(Dataset.tenant_id == tid, Dataset.slug == "seo-audit"))).scalar_one_or_none()
    if aud is not None:
        for (data,) in (await db.execute(select(DatasetRecord.data).where(DatasetRecord.dataset_id == aud.id).limit(5000))).all():
            issues += len((data or {}).get("issues") or [])

    pipes = list((await db.execute(select(Pipeline).where(Pipeline.tenant_id == tid))).scalars())
    return {
        "site": prof.get("website") or (tenant.website if tenant else None),
        "brand": prof.get("brand") or (tenant.name if tenant else ""),
        "site_type": prof.get("site_type_label") or prof.get("site_type"),
        "rooms": rooms,
        "totals": {
            "rooms_active": sum(1 for r in rooms if r["active"]), "rooms": len(rooms), "agents": len(agents),
            "workflows": len(pipes), "scheduled": sum(1 for p in pipes if p.enabled and p.trigger_type == "schedule"),
            "runs_week": len(runs_week), "succeeded_week": run_counts.get("succeeded", 0), "failed_week": run_counts.get("failed", 0),
            "success_rate": round(100 * run_counts.get("succeeded", 0) / finished) if finished else None,
            "running": running, "waiting": waiting,
            "blogs": len(content), "posted": len(posted), "posted_week": sum(1 for c in posted if c.published_at >= week),
            "blogs_with_image": with_image, "blog_images": blog_images, "site_pictures": len(library),
            "datasets": ds_count, "rows": rows_total, "rows_week": rows_week,
            "keywords": by_slug.get("seo-keyword-map", 0), "planned_pages": by_slug.get("seo-page-plan", 0),
            "city_pages": by_slug.get("seo-locations", 0), "audited_pages": by_slug.get("seo-audit", 0), "audit_issues": issues,
            "leads": by_slug.get("leads", 0), "images_found": by_slug.get("images-library", 0),
        },
        "seo": {"last_post_at": iso(max((c.published_at for c in posted), default=None)),
                "next_post_at": (schedule or {}).get("next_post_at"), "every_minutes": (schedule or {}).get("every_minutes"),
                "workflow": (schedule or {}).get("workflow")},
        "recent_posts": [_article_change(c, {}, set()) for c in content[:6]],
    }


@router.get("/collected")
async def collected(limit: int = Query(120, ge=1, le=500), principal: Principal = Depends(current_principal),
                    db: AsyncSession = Depends(get_db)):
    from aentazo.api.datasets import dataset_rooms

    tid = principal.tenant_id
    tenant = await db.get(Tenant, tid)
    prof = ((tenant.settings or {}) if tenant else {}).get("business_profile") or {}
    pictures: list[dict[str, Any]] = []
    seen: set[str] = set()

    def add(url: str | None, **kw: Any) -> None:
        if url and url not in seen and len(pictures) < limit:
            seen.add(url)
            pictures.append({"url": url, **kw})

    for c in (await db.execute(select(ContentItem).where(ContentItem.tenant_id == tid).order_by(ContentItem.created_at.desc()).limit(100))).scalars():
        for im in c.images or []:
            if isinstance(im, dict):
                add(im.get("url"), source="blog", label=im.get("alt") or c.title, page=im.get("page_url") or im.get("source_url"),
                    detail=" · ".join(str(x) for x in (im.get("match"), im.get("license"), im.get("credit")) if x), content_id=str(c.id),
                    at=iso(c.created_at))
    for x in prof.get("image_library") or []:
        if isinstance(x, dict):
            add(x.get("url"), source="uploaded" if x.get("uploaded") else "website", label=x.get("alt") or x.get("caption") or x.get("heading") or "",
                page=x.get("page"), detail=", ".join((x.get("own_words") or x.get("words") or [])[:6]), content_id=None, at=None)

    datasets = list((await db.execute(select(Dataset).where(Dataset.tenant_id == tid))).scalars())
    meta = await dataset_rooms(db, tid, datasets)
    by_id = {d.id: d for d in datasets}
    rows = []
    recs = (await db.execute(select(DatasetRecord).where(DatasetRecord.tenant_id == tid).order_by(DatasetRecord.updated_at.desc()).limit(limit * 3))).scalars()
    for r in recs:
        d = by_id.get(r.dataset_id)
        if d is None:
            continue
        data = r.data or {}
        img = record_image(data)
        if img:
            add(img, source="scraped", label=record_title(data, r.key), page=r.source_url, detail=d.name, content_id=None, at=iso(r.updated_at))
        if len(rows) < limit:
            room = (meta.get(d.id) or {}).get("room")
            rows.append({"id": str(r.id), "dataset_id": str(d.id), "dataset": d.name, "room": room, "title": record_title(data, r.key),
                         "key": r.key, "image": img, "source_url": r.source_url, "host": _host(r.source_url),
                         "fields": {k: v for k, v in list(data.items())[:8] if not isinstance(v, dict | list) or (isinstance(v, list) and len(v) <= 6)},
                         "updated_at": iso(r.updated_at)})
    return {"pictures": pictures, "rows": rows,
            "counts": {"pictures": len(pictures), "rows": len(rows), "sites": len({x["host"] for x in rows if x["host"]})}}
