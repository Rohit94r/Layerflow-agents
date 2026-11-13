from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select
from app.core.db import session_factory
from app.models import Article, Job, Publication, SocialPost, Source, Tenant, TenantMembership, User
from app.queue import jobs as q
from app.core.security import hash_password
from app.core.security import CSRF_COOKIE


@pytest.mark.asyncio
async def test_tenant_article_is_not_listed_or_read_by_other_workspace(client, tenant):
    async with session_factory()() as db:
        other = Tenant(slug="second-test-company", name="Second Test Company", domain=None, timezone="UTC", settings={})
        db.add(other)
        await db.flush()
        user = User(tenant_id=other.id, email="owner@second.example", name="Second Owner", role="owner", password_hash=hash_password("second-password"))
        db.add(user)
        await db.flush()
        db.add(TenantMembership(tenant_id=other.id, user_id=user.id, role="owner", active=True))
        article = Article(tenant_id=other.id, category="brief", title="Private second company article", state="queued")
        db.add(article)
        await db.commit()
        article_id = article.id

    await client.post("/api/v1/auth/login", json={"email": "owner@ten.example", "password": "correct-horse-battery"})
    from app.core.security import CSRF_COOKIE
    client.headers["X-CSRF-Token"] = client.cookies.get(CSRF_COOKIE)
    listed = await client.get("/api/v1/articles")
    assert listed.status_code == 200
    assert all("Private second company article" not in item["title"] for item in listed.json()["items"])
    detail = await client.get(f"/api/v1/articles/{article_id}")
    assert detail.status_code == 404
    searched = await client.get("/api/v1/search", params={"q": "Private second"})
    assert searched.status_code == 200
    assert searched.json()["articles"] == []


@pytest.mark.asyncio
async def test_worker_rejects_cross_tenant_article_job_before_handler(worker, tenant):
    async with session_factory()() as db:
        other = Tenant(slug="second-test-company", name="Second Test Company", domain=None, timezone="UTC", settings={})
        db.add(other)
        await db.flush()
        article = Article(tenant_id=other.id, category="brief", title="Other tenant", state="queued")
        db.add(article)
        await db.flush()
        job = await q.enqueue(db, tenant_id=tenant.id, type="research", article_id=article.id)
        job.status = "running"
        job.attempts = 1
        await db.commit()
        job_id = job.id

    async with session_factory()() as db:
        job = await db.get(Job, job_id)
    result = await worker.process(job)
    assert result == "failed"
    async with session_factory()() as db:
        saved = await db.get(Job, job_id)
        assert saved.status == "failed"
        assert "does not belong" in saved.last_error


@pytest.mark.asyncio
@pytest.mark.parametrize("job_type", ["publish", "distribute", "social", "discover"])
async def test_worker_rejects_cross_tenant_connector_references(worker, tenant, job_type):
    async with session_factory()() as db:
        other = Tenant(slug="second-test-company", name="Second Test Company", timezone="UTC", settings={})
        db.add(other)
        await db.flush()
        payload = {}
        if job_type in {"publish", "distribute", "social"}:
            article = Article(tenant_id=other.id, category="brief", title="Private", state="approved")
            db.add(article)
            await db.flush()
            if job_type == "publish":
                publication = Publication(tenant_id=other.id, article_id=article.id, target="webhook", status="scheduled", idempotency_key=uuid.uuid4().hex)
                db.add(publication)
                await db.flush()
                payload["publication_id"] = str(publication.id)
            elif job_type == "distribute":
                post = SocialPost(tenant_id=other.id, article_id=article.id, text="private", status="approved")
                db.add(post)
                await db.flush()
                payload["social_post_id"] = str(post.id)
            else:
                payload["article_id"] = str(article.id)
        else:
            source = Source(tenant_id=other.id, kind="rss", name="Other source", url="https://example.com/feed.xml", weight=1.0)
            db.add(source)
            await db.flush()
            payload["source_id"] = str(source.id)
        job = await q.enqueue(db, tenant_id=tenant.id, type=job_type, payload=payload)
        job.status = "running"
        job.attempts = 1
        await db.commit()
        job_id = job.id

    async with session_factory()() as db:
        job = await db.get(Job, job_id)
    assert await worker.process(job) == "failed"
    async with session_factory()() as db:
        assert (await db.get(Job, job_id)).status == "failed"


@pytest.mark.asyncio
async def test_invited_user_can_switch_workspace_and_invitation_is_one_time(client, tenant):
    signed_in = await client.post("/api/v1/auth/login", json={
        "email": "owner@ten.example", "password": "correct-horse-battery",
    })
    assert signed_in.status_code == 200
    client.headers["X-CSRF-Token"] = client.cookies.get(CSRF_COOKIE)
    denied = await client.get("/api/v1/platform/tenants")
    assert denied.status_code == 403
    async with session_factory()() as db:
        other = Tenant(slug="second-test-company", name="Second Test Company", timezone="UTC", settings={})
        db.add(other)
        owner = (await db.execute(select(User).where(User.email == "owner@ten.example"))).scalar_one()
        owner.platform_role = "operator"
        await db.commit()
        other_id = str(other.id)

    invited = await client.post(f"/api/v1/platform/tenants/{other_id}/invitations", json={
        "email": "owner@ten.example", "role": "editor",
    })
    assert invited.status_code == 201
    token = invited.json()["token"]
    accepted = await client.post("/api/v1/auth/invitations/accept", json={
        "token": token, "email": "owner@ten.example", "password": "correct-horse-battery",
    })
    assert accepted.status_code == 200
    assert accepted.json()["user"]["role"] == "owner"
    replay = await client.post("/api/v1/auth/invitations/accept", json={
        "token": token, "email": "owner@ten.example", "password": "correct-horse-battery",
    })
    assert replay.status_code == 410

    workspaces = await client.get("/api/v1/auth/workspaces")
    assert {w["id"] for w in workspaces.json()["items"]} == {str(tenant.id), other_id}
    switched = await client.post("/api/v1/auth/workspaces/switch", json={"tenant_id": other_id})
    assert switched.status_code == 200
    me = await client.get("/api/v1/auth/me")
    assert me.json()["tenant"]["id"] == other_id
    assert me.json()["user"]["role"] == "owner"
    async with session_factory()() as db:
        duplicate = User(
            tenant_id=uuid.UUID(other_id), email="owner@ten.example", name="Duplicate identity",
            role="owner", password_hash=hash_password("correct-horse-battery"),
        )
        db.add(duplicate)
        await db.flush()
        db.add(TenantMembership(tenant_id=uuid.UUID(other_id), user_id=duplicate.id, role="owner", active=True))
        await db.commit()
    ambiguous = await client.post("/api/v1/auth/login", json={
        "email": "owner@ten.example", "password": "correct-horse-battery",
    })
    assert ambiguous.status_code == 409
    assert ambiguous.json()["error"]["code"] == "workspace_required"
    back_to_ten = await client.post("/api/v1/auth/workspaces/switch", json={"tenant_id": str(tenant.id)})
    assert back_to_ten.status_code == 200
    suspended = await client.patch(f"/api/v1/platform/tenants/{other_id}", json={"status": "suspended"})
    assert suspended.status_code == 200
    assert [w["id"] for w in (await client.get("/api/v1/auth/workspaces")).json()["items"]] == [str(tenant.id)]
    denied_switch = await client.post("/api/v1/auth/workspaces/switch", json={"tenant_id": other_id})
    assert denied_switch.status_code == 404

