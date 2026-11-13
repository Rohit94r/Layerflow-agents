"""Tenant-isolated document ingestion, chunking, embeddings and citation retrieval."""

from __future__ import annotations

import hashlib
import math
import re
import uuid
from datetime import UTC, datetime
from typing import Any

import trafilatura
from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.db import session_factory, utcnow
from app.models import KnowledgeChunk, KnowledgeDocument, KnowledgeVersion, Tenant
from app.providers.registry import GuardedProvider
from app.queue.jobs import PermanentError, RetryableError
from app.services.fetcher import Fetcher, FetchError

CHUNK_CHARS = 1400
CHUNK_OVERLAP = 180
MAX_CHUNKS = 500


def _chunks(text: str) -> list[str]:
    text = re.sub(r"\s+", " ", text).strip()
    out = []
    start = 0
    while start < len(text) and len(out) < MAX_CHUNKS:
        end = min(len(text), start + CHUNK_CHARS)
        if end < len(text):
            boundary = text.rfind(". ", start + CHUNK_CHARS // 2, end)
            if boundary > start:
                end = boundary + 1
        part = text[start:end].strip()
        if part:
            out.append(part)
        if end >= len(text):
            break
        start = max(start + 1, end - CHUNK_OVERLAP)
    return out


async def ingest_document(document_id: uuid.UUID, tenant_id: uuid.UUID, provider: GuardedProvider, fetcher: Fetcher) -> dict[str, Any]:
    async with session_factory()() as db:
        document = await db.get(KnowledgeDocument, document_id)
        tenant = await db.get(Tenant, tenant_id)
        if document is None or document.tenant_id != tenant_id or tenant is None or tenant.status != "active":
            raise PermanentError("Knowledge document does not belong to an active job workspace")
        document.status = "processing"
        document.last_error = None
        source_text, source_url = document.source_text, document.source_url
        await db.commit()
    try:
        if source_url:
            fetched = await fetcher.fetch(source_url, respect_robots=True, use_cache=False, max_bytes=2_000_000)
            if fetched.content_type in {"text/html", "application/xhtml+xml"}:
                source_text = trafilatura.extract(fetched.text, include_comments=False, include_tables=True) or ""
            else:
                source_text = fetched.text
            source_url = fetched.final_url
        text = re.sub(r"\s+", " ", source_text or "").strip()
        if len(text) < 20:
            raise PermanentError("Knowledge source did not contain enough readable text")
        chunks = _chunks(text)
        if not chunks:
            raise PermanentError("Knowledge source produced no chunks")
        vectors: list[list[float] | None] = [None] * len(chunks)
        settings = get_settings()
        try:
            vectors = []
            for offset in range(0, len(chunks), 32):
                batch = await provider.embed(model=settings.model_embed, texts=chunks[offset : offset + 32])
                if len(batch) != len(chunks[offset : offset + 32]):
                    raise ValueError("Embedding provider returned the wrong number of vectors")
                vectors.extend(batch)
        except Exception as exc:
            raise RetryableError(f"Embedding provider failed: {exc.__class__.__name__}") from exc
        digest = hashlib.sha256(text.encode()).hexdigest()
        async with session_factory()() as db:
            document = await db.get(KnowledgeDocument, document_id)
            if document is None or document.tenant_id != tenant_id:
                raise PermanentError("Knowledge document was removed during ingestion")
            limits = (((tenant.settings or {}).get("commercial") or {}).get("limits") or {})
            storage_limit = limits.get("max_knowledge_bytes")
            if storage_limit is not None:
                used = int(await db.scalar(select(func.coalesce(func.sum(KnowledgeVersion.content_bytes), 0))
                    .join(KnowledgeDocument, KnowledgeDocument.id == KnowledgeVersion.document_id)
                    .where(KnowledgeDocument.tenant_id == tenant_id)) or 0)
                prior = await db.get(KnowledgeVersion, document.current_version_id) if document.current_version_id else None
                replacing_bytes = prior.content_bytes if prior else 0
                if used - replacing_bytes + len(text.encode("utf-8")) > int(storage_limit):
                    raise PermanentError("Workspace knowledge storage limit has been reached")
            current = await db.get(KnowledgeVersion, document.current_version_id) if document.current_version_id else None
            version_no = (current.version + 1) if current else 1
            version = KnowledgeVersion(
                document_id=document.id, version=version_no, content_hash=digest, content_text=text,
                content_bytes=len(text.encode("utf-8")),
                source_url=source_url, observed_at=utcnow(), status="ready",
            )
            db.add(version)
            await db.flush()
            for ordinal, (chunk, embedding) in enumerate(zip(chunks, vectors, strict=True)):
                db.add(KnowledgeChunk(
                    tenant_id=tenant_id, document_id=document.id, version_id=version.id,
                    ordinal=ordinal, content=chunk, embedding=embedding,
                    metadata_json={"source_url": source_url, "observed_at": version.observed_at.isoformat()},
                ))
            document.current_version_id = version.id
            document.status = "ready"
            document.source_url = source_url
            document.source_text = None
            document.updated_at = utcnow()
            from app.services.workflows import dispatch_record_change

            await dispatch_record_change(
                db, tenant_id=tenant_id, record_type="knowledge_document", action="created",
                record={"id": str(document.id), "title": document.title, "version": version_no, "status": "ready"},
            )
            await db.commit()
            return {"document_id": str(document.id), "version": version_no, "chunks": len(chunks)}
    except Exception as exc:
        async with session_factory()() as db:
            document = await db.get(KnowledgeDocument, document_id)
            if document is not None and document.tenant_id == tenant_id:
                document.status = "failed"
                document.last_error = f"{exc.__class__.__name__}: {str(exc)[:500]}"
                await db.commit()
        raise


def _cosine(a: list[float], b: list[float]) -> float:
    if len(a) != len(b) or not a:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


async def search_knowledge(query: str, tenant_id: uuid.UUID, provider: GuardedProvider, top_k: int = 5) -> list[dict[str, Any]]:
    query_vector = None
    try:
        query_vector = (await provider.embed(model=get_settings().model_embed, texts=[query]))[0]
    except Exception:
        query_vector = None
    async with session_factory()() as db:
        rows = (await db.execute(select(KnowledgeChunk, KnowledgeDocument, KnowledgeVersion)
            .join(KnowledgeDocument, KnowledgeDocument.id == KnowledgeChunk.document_id)
            .join(KnowledgeVersion, KnowledgeVersion.id == KnowledgeChunk.version_id)
            .where(KnowledgeChunk.tenant_id == tenant_id, KnowledgeDocument.tenant_id == tenant_id,
                   KnowledgeDocument.status == "ready", KnowledgeDocument.current_version_id == KnowledgeChunk.version_id,
                   KnowledgeVersion.status == "ready")
            .order_by(KnowledgeChunk.created_at.desc()).limit(5000))).all()
    terms = {x.lower() for x in re.findall(r"[\w-]+", query) if len(x) > 2}
    scored = []
    for chunk, document, version in rows:
        # The deterministic mock embeds tokens into a small hash vector. Hash
        # collisions can look semantically relevant, so use lexical ranking for
        # mock runs and tests instead of returning unrelated chunks.
        if provider.name != "mock" and query_vector is not None and chunk.embedding:
            score = _cosine(query_vector, chunk.embedding)
        else:
            content_terms = {x.lower() for x in re.findall(r"[\w-]+", chunk.content) if len(x) > 2}
            score = len(terms & content_terms) / max(1, len(terms))
        if score > 0:
            scored.append((score, chunk, document, version))
    scored.sort(key=lambda row: row[0], reverse=True)
    return [{
        "document_id": str(document.id), "title": document.title, "version": version.version,
        "source_url": version.source_url, "observed_at": version.observed_at.isoformat(),
        "chunk_id": str(chunk.id), "ordinal": chunk.ordinal, "score": round(score, 4),
        "excerpt": chunk.content[:1200],
    } for score, chunk, document, version in scored[:top_k]]
