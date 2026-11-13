from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.core.db import session_factory
from app.core.security import CSRF_COOKIE
from app.models import KnowledgeDocument, Tenant
from app.providers.registry import get_provider
from app.services.knowledge import ingest_document


@pytest.mark.asyncio
async def test_knowledge_ingestion_citations_and_tenant_isolation(client, tenant, worker):
    signed_in = await client.post("/api/v1/auth/login", json={
        "email": "owner@ten.example", "password": "correct-horse-battery",
    })
    assert signed_in.status_code == 200
    client.headers["X-CSRF-Token"] = client.cookies.get(CSRF_COOKIE)
    content = (
        "Northbridge College admissions open on 15 January. The institution offers MBA and BBA programs in Pune. "
        "Applicants should submit the official transcript and entrance test results before the stated deadline. "
    ) * 5
    created = await client.post("/api/v1/knowledge", json={"title": "Northbridge admissions", "text": content})
    assert created.status_code == 202, created.text
    await worker.drain()
    document = await client.get(f"/api/v1/knowledge/{created.json()['document']['id']}")
    assert document.status_code == 200
    assert document.json()["document"]["status"] == "ready"
    assert document.json()["document"]["chunk_count"] >= 1
    results = await client.post("/api/v1/knowledge/search", json={"query": "Northbridge College admissions deadline", "top_k": 3})
    assert results.status_code == 200
    assert results.json()["items"]
    assert "source_url" in results.json()["items"][0]
    assert "observed_at" in results.json()["items"][0]

    async with session_factory()() as db:
        other = Tenant(slug="knowledge-other", name="Knowledge Other", timezone="UTC", settings={})
        db.add(other)
        await db.flush()
        private = KnowledgeDocument(
            tenant_id=other.id, title="Private Moonstone enrollment", source_type="text",
            source_text="Moonstone Academy enrollment uses a private student register code ZXQ-94821 for Fall admissions.",
            status="queued",
        )
        db.add(private)
        await db.commit()
        other_id, document_id = other.id, private.id
    await ingest_document(document_id, other_id, get_provider(), worker.fetcher)
    hidden = await client.post("/api/v1/knowledge/search", json={"query": "Moonstone ZXQ-94821"})
    assert hidden.status_code == 200
    assert hidden.json()["items"] == []

    deleted = await client.delete(f"/api/v1/knowledge/{created.json()['document']['id']}")
    assert deleted.status_code == 200
    async with session_factory()() as db:
        assert await db.scalar(select(KnowledgeDocument.id).where(KnowledgeDocument.id == uuid.UUID(created.json()["document"]["id"]))) is None
