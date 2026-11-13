"""Tenant-scoped knowledge documents, ingestion status, citations and deletion."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import audit
from app.core.db import utcnow
from app.core.deps import ROLE_CONTENT, Principal, current_principal, get_db, require
from app.core.errors import not_found
from app.models import KnowledgeChunk, KnowledgeDocument, KnowledgeVersion
from app.queue import jobs as queue
from app.schemas import KnowledgeDocumentIn, KnowledgeSearchIn
from app.services.knowledge import search_knowledge
from app.providers.registry import get_provider

router = APIRouter(prefix="/knowledge", tags=["knowledge"])


def _out(row: KnowledgeDocument, version: KnowledgeVersion | None = None, chunks: int = 0) -> dict:
    return {
        "id": str(row.id), "title": row.title, "source_url": row.source_url,
        "source_type": row.source_type, "status": row.status, "last_error": row.last_error,
        "current_version_id": str(row.current_version_id) if row.current_version_id else None,
        "version": version.version if version else None, "content_hash": version.content_hash if version else None,
        "observed_at": version.observed_at.isoformat() if version else None, "chunk_count": chunks,
        "created_at": row.created_at.isoformat(), "updated_at": row.updated_at.isoformat(),
    }


@router.post("", status_code=202)
async def create_document(body: KnowledgeDocumentIn, principal: Principal = Depends(require(ROLE_CONTENT)), db: AsyncSession = Depends(get_db)):
    document = KnowledgeDocument(
        tenant_id=principal.tenant_id, title=body.title,
        source_url=str(body.source_url) if body.source_url else None,
        source_text=body.text, source_type="url" if body.source_url else "text",
        status="queued", created_by=principal.user.id,
    )
    db.add(document)
    await db.flush()
    job = await queue.enqueue(db, tenant_id=principal.tenant_id, type="knowledge_ingest",
                              payload={"document_id": str(document.id)}, dedupe_key=f"knowledge:{document.id}",
                              created_by=principal.user.id)
    audit(db, tenant_id=principal.tenant_id, actor_type="user", actor_id=principal.user.id,
          action="knowledge.ingest", entity="knowledge_document", entity_id=document.id,
          detail={"source_type": document.source_type})
    await db.commit()
    return {"document": _out(document), "job_id": str(job.id)}


@router.get("")
async def list_documents(principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(KnowledgeDocument).where(KnowledgeDocument.tenant_id == principal.tenant_id)
                             .order_by(KnowledgeDocument.updated_at.desc()).limit(200))).scalars().all()
    result = []
    for row in rows:
        version = await db.get(KnowledgeVersion, row.current_version_id) if row.current_version_id else None
        count = await db.scalar(select(func.count()).select_from(KnowledgeChunk).where(
            KnowledgeChunk.tenant_id == principal.tenant_id, KnowledgeChunk.document_id == row.id,
            KnowledgeChunk.version_id == row.current_version_id,
        )) if row.current_version_id else 0
        result.append(_out(row, version, int(count or 0)))
    return {"items": result}


@router.get("/{document_id}")
async def get_document(document_id: str, principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    try:
        did = uuid.UUID(document_id)
    except ValueError as exc:
        raise not_found("knowledge document") from exc
    row = (await db.execute(select(KnowledgeDocument).where(
        KnowledgeDocument.id == did, KnowledgeDocument.tenant_id == principal.tenant_id,
    ))).scalar_one_or_none()
    if row is None:
        raise not_found("knowledge document")
    version = await db.get(KnowledgeVersion, row.current_version_id) if row.current_version_id else None
    count = await db.scalar(select(func.count()).select_from(KnowledgeChunk).where(
        KnowledgeChunk.tenant_id == principal.tenant_id, KnowledgeChunk.document_id == row.id,
        KnowledgeChunk.version_id == row.current_version_id,
    )) if row.current_version_id else 0
    return {"document": _out(row, version, int(count or 0)), "content": version.content_text if version else None}


@router.post("/{document_id}/reindex", status_code=202)
async def reindex_document(document_id: str, principal: Principal = Depends(require(ROLE_CONTENT)), db: AsyncSession = Depends(get_db)):
    try:
        did = uuid.UUID(document_id)
    except ValueError as exc:
        raise not_found("knowledge document") from exc
    document = (await db.execute(select(KnowledgeDocument).where(
        KnowledgeDocument.id == did, KnowledgeDocument.tenant_id == principal.tenant_id,
    ))).scalar_one_or_none()
    if document is None:
        raise not_found("knowledge document")
    if document.source_type == "text" and document.current_version_id:
        version = await db.get(KnowledgeVersion, document.current_version_id)
        document.source_text = version.content_text if version else document.source_text
    document.status = "queued"
    document.last_error = None
    document.updated_at = utcnow()
    job = await queue.enqueue(db, tenant_id=principal.tenant_id, type="knowledge_ingest",
                              payload={"document_id": str(document.id)}, dedupe_key=f"knowledge-reindex:{document.id}:{utcnow().isoformat()}",
                              created_by=principal.user.id)
    audit(db, tenant_id=principal.tenant_id, actor_type="user", actor_id=principal.user.id,
          action="knowledge.reindex", entity="knowledge_document", entity_id=document.id)
    await db.commit()
    return {"document": _out(document), "job_id": str(job.id)}


@router.delete("/{document_id}")
async def delete_document(document_id: str, principal: Principal = Depends(require(ROLE_CONTENT)), db: AsyncSession = Depends(get_db)):
    try:
        did = uuid.UUID(document_id)
    except ValueError as exc:
        raise not_found("knowledge document") from exc
    document = (await db.execute(select(KnowledgeDocument).where(
        KnowledgeDocument.id == did, KnowledgeDocument.tenant_id == principal.tenant_id,
    ))).scalar_one_or_none()
    if document is None:
        raise not_found("knowledge document")
    audit(db, tenant_id=principal.tenant_id, actor_type="user", actor_id=principal.user.id,
          action="knowledge.delete", entity="knowledge_document", entity_id=document.id)
    await db.delete(document)
    await db.commit()
    return {"ok": True}


@router.post("/search")
async def query_knowledge(body: KnowledgeSearchIn, principal: Principal = Depends(current_principal)):
    items = await search_knowledge(body.query, principal.tenant_id, get_provider(), top_k=body.top_k)
    return {"items": items}
