"""Content produced by pipelines: review (approve / reject), edit variants, publish to connections."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from aentazo.core.audit import audit
from aentazo.core.db import utcnow
from aentazo.core.deps import (
    Principal,
    current_principal,
    get_db,
    require,
)
from aentazo.core.errors import ApiError
from aentazo.models import ContentItem, Pipeline, PipelineRun
from aentazo.platform.content import make_variant
from aentazo.platform.quality import mark_reviewed
from aentazo.platform.publishing import default_connections, load_connections
from aentazo.platform.runtime import resume_run
from aentazo.platform.schemas import ContentPatch, PublishIn, RejectIn
from aentazo.platform.serializers import content_out
from aentazo.queue.jobs import enqueue
from aentazo.api.common import owned

router = APIRouter(prefix="/content", tags=["content"])


async def _name(db: AsyncSession, c: ContentItem) -> str | None:
    if not c.pipeline_id:
        return None
    p = await db.get(Pipeline, c.pipeline_id)
    return p.name if p else None


async def _maybe_resume(db: AsyncSession, c: ContentItem) -> None:
    """A decision on content from a paused run lets that run continue (its publisher step runs again)."""
    if c.run_id:
        run = await db.get(PipelineRun, c.run_id)
        if run is not None and run.status == "awaiting_approval":
            await resume_run(db, run)


async def pipeline_rooms(db: AsyncSession, tenant_id: uuid.UUID) -> dict[uuid.UUID, str]:
    """Which room each workflow belongs to: by its name in a room's workflows, else by the room of its first agent."""
    from aentazo.harness.registry import get_registry
    from aentazo.models import Agent

    reg = get_registry()
    by_name = {w.name: t.key for t in reg.teams.values() for w in t.workflows}
    kinds = dict((await db.execute(select(Agent.id, Agent.kind).where(Agent.tenant_id == tenant_id))).all())
    out: dict[uuid.UUID, str] = {}
    for p in (await db.execute(select(Pipeline).where(Pipeline.tenant_id == tenant_id))).scalars():
        room = by_name.get(p.name)
        if room is None:
            for s in p.steps or []:
                try:
                    m = reg.get(kinds.get(uuid.UUID(str(s.get("agent_id")))) or "")
                except (ValueError, TypeError):
                    m = None
                if m is not None and m.team in reg.teams:
                    room = m.team
                    break
        if room:
            out[p.id] = room
    return out


@router.get("/rooms")
async def content_rooms(principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    """The Content page's left list: every room that has tables or content in this workspace, with item counts."""
    from aentazo.api.datasets import dataset_rooms
    from aentazo.harness.registry import get_registry
    from aentazo.models import Dataset
    from aentazo.platform.datasets import record_counts

    reg = get_registry()
    ds = list((await db.execute(select(Dataset).where(Dataset.tenant_id == principal.tenant_id).order_by(Dataset.created_at))).scalars())
    counts = await record_counts(db, [d.id for d in ds])
    meta = await dataset_rooms(db, principal.tenant_id, ds)
    rooms: dict[str, dict] = {}

    def room(key: str | None) -> dict:
        t = reg.teams.get(key or "")
        k = t.key if t else "other"
        if k not in rooms:
            rooms[k] = {"key": k, "name": t.name if t else "Other", "color": t.color if t else "#64748b", "icon": t.icon if t else "Folder",
                        "order": t.order if t else 999, "tables": [], "content_count": 0, "record_count": 0}
        return rooms[k]

    for d in ds:
        r = room(((meta.get(d.id) or {}).get("room") or {}).get("key"))
        n = counts.get(d.id, 0)
        r["tables"].append({"kind": "dataset", "id": str(d.id), "name": d.name, "slug": d.slug, "description": d.description or "",
                            "fields": d.fields or [], "key_field": d.key_field, "count": n,
                            "last_record_at": (meta.get(d.id) or {}).get("last_record_at")})
        r["record_count"] += n
    pr = await pipeline_rooms(db, principal.tenant_id)
    for pid, n in (await db.execute(select(ContentItem.pipeline_id, func.count()).where(ContentItem.tenant_id == principal.tenant_id)
                                    .group_by(ContentItem.pipeline_id))).all():
        key = pr.get(pid) if pid else None
        r = room(key if key else ("content" if "content" in reg.teams else None))
        r["content_count"] += int(n)
    for r in rooms.values():
        r["item_count"] = r["record_count"] + r["content_count"]
    items = sorted(rooms.values(), key=lambda r: (r["order"], r["name"]))
    return {"items": items}


@router.get("")
async def list_content(
    status: str | None = None,
    q: str | None = None,
    pipeline_id: str | None = None,
    room: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(ContentItem).where(ContentItem.tenant_id == principal.tenant_id)
    if status:
        stmt = stmt.where(ContentItem.status.in_(status.split(",")))
    if pipeline_id:
        try:
            stmt = stmt.where(ContentItem.pipeline_id == uuid.UUID(pipeline_id))
        except ValueError:
            return {"items": [], "total": 0}
    if room:
        from aentazo.harness.registry import get_registry

        pr = await pipeline_rooms(db, principal.tenant_id)
        ids = [pid for pid, k in pr.items() if k == room]
        cond = ContentItem.pipeline_id.in_(ids) if ids else ContentItem.id.is_(None)
        if room == "other" or room == ("content" if "content" in get_registry().teams else "other"):
            # content that no room's workflow wrote belongs to the Content room (or "Other" without one)
            cond = or_(cond, ContentItem.pipeline_id.is_(None), ContentItem.pipeline_id.not_in(list(pr)) if pr else ContentItem.id.is_not(None))
        stmt = stmt.where(cond)
    if q:
        like = f"%{q.strip().lower()}%"
        stmt = stmt.where(or_(func.lower(ContentItem.title).like(like), func.lower(ContentItem.summary).like(like)))
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = list((await db.execute(stmt.order_by(ContentItem.created_at.desc()).limit(limit).offset(offset))).scalars())
    names = dict((await db.execute(select(Pipeline.id, Pipeline.name).where(Pipeline.tenant_id == principal.tenant_id))).all())
    return {"items": [content_out(c, names.get(c.pipeline_id)) for c in rows], "total": int(total)}


@router.get("/{content_id}")
async def get_content(content_id: str, principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    c = await owned(db, ContentItem, content_id, principal.tenant_id, "content")
    return content_out(c, await _name(db, c))


@router.patch("/{content_id}")
async def patch_content(content_id: str, body: ContentPatch, principal: Principal = Depends(require("content.approve")), db: AsyncSession = Depends(get_db)):
    c = await owned(db, ContentItem, content_id, principal.tenant_id, "content")
    if body.title is not None:
        c.title = body.title
    if body.summary is not None:
        c.summary = body.summary
    if body.tags is not None:
        c.tags = [t.strip() for t in body.tags if t.strip()]
    if body.variants is not None:
        c.variants = [make_variant(v.format, v.body, v.title) for v in body.variants]
    audit(db, tenant_id=principal.tenant_id, actor_type="user", actor_id=principal.user.id, action="content.edited", entity="content",
          entity_id=c.id, detail={"message": f"Edited '{c.title[:80]}'"})
    await db.commit()
    await db.refresh(c)
    return content_out(c, await _name(db, c))


@router.post("/{content_id}/approve")
async def approve(content_id: str, principal: Principal = Depends(require("content.approve")), db: AsyncSession = Depends(get_db)):
    c = await owned(db, ContentItem, content_id, principal.tenant_id, "content")
    if c.status == "published":
        raise ApiError(409, "already_published", "This content is already published")
    c.status = "approved"
    c.reject_reason = None
    c.quality = mark_reviewed(c.quality, principal.user.id, utcnow().isoformat())  # a person reviewed it: the score hold no longer applies
    await _maybe_resume(db, c)
    audit(db, tenant_id=principal.tenant_id, actor_type="user", actor_id=principal.user.id, action="content.approved", entity="content",
          entity_id=c.id, detail={"message": f"Approved '{c.title[:80]}'"})
    await db.commit()
    await db.refresh(c)
    return content_out(c, await _name(db, c))


@router.post("/{content_id}/reject")
async def reject(content_id: str, body: RejectIn, principal: Principal = Depends(require("content.approve")), db: AsyncSession = Depends(get_db)):
    c = await owned(db, ContentItem, content_id, principal.tenant_id, "content")
    if c.status == "published":
        raise ApiError(409, "already_published", "Published content cannot be rejected")
    c.status = "rejected"
    c.reject_reason = body.reason
    await _maybe_resume(db, c)
    audit(db, tenant_id=principal.tenant_id, actor_type="user", actor_id=principal.user.id, action="content.rejected", entity="content",
          entity_id=c.id, detail={"message": f"Rejected '{c.title[:80]}': {body.reason[:200]}"})
    await db.commit()
    await db.refresh(c)
    return content_out(c, await _name(db, c))


@router.post("/{content_id}/publish")
async def publish(content_id: str, body: PublishIn | None = None, principal: Principal = Depends(require("content.approve")), db: AsyncSession = Depends(get_db)):
    c = await owned(db, ContentItem, content_id, principal.tenant_id, "content")
    if c.status == "rejected":
        raise ApiError(409, "rejected", "Rejected content cannot be published; approve it first")
    ids = (body.connection_ids if body and body.connection_ids else None) or await default_connections(db, c)
    conns = await load_connections(db, principal.tenant_id, ids)
    if not conns:
        raise ApiError(422, "no_connections", "No connections to publish to. Add one under Connections.")
    if c.status == "draft":
        c.status = "approved"  # publishing is an explicit human decision
    c.quality = mark_reviewed(c.quality, principal.user.id, utcnow().isoformat())
    await enqueue(db, tenant_id=principal.tenant_id, type="content_publish", created_by=principal.user.id, max_attempts=4,
                  payload={"content_id": str(c.id), "connection_ids": [str(x.id) for x in conns]}, dedupe_key=f"content_publish:{c.id}")
    audit(db, tenant_id=principal.tenant_id, actor_type="user", actor_id=principal.user.id, action="content.publish_requested", entity="content",
          entity_id=c.id, detail={"message": f"Publishing '{c.title[:80]}' to {len(conns)} connection(s)"})
    await db.commit()
    await db.refresh(c)
    return content_out(c, await _name(db, c))


@router.delete("/{content_id}", status_code=204)
async def delete_content(content_id: str, principal: Principal = Depends(require("content.approve")), db: AsyncSession = Depends(get_db)):
    c = await owned(db, ContentItem, content_id, principal.tenant_id, "content")
    await db.delete(c)
    await db.commit()
    return Response(status_code=204)
