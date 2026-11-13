from __future__ import annotations

import uuid

import httpx
import pytest
from sqlalchemy import select

from app.core.db import session_factory
from app.models import ApiKey


@pytest.mark.asyncio
async def test_scoped_api_key_read_run_rotate_and_revoke(client, tenant):
    signed_in = await client.post("/api/v1/auth/login", json={
        "email": "owner@ten.example", "password": "correct-horse-battery",
    })
    assert signed_in.status_code == 200
    from app.core.security import CSRF_COOKIE
    client.headers["X-CSRF-Token"] = client.cookies.get(CSRF_COOKIE)
    await client.post("/api/v1/workflow-packs/education-catalog/install")
    workflow = next(w for w in (await client.get("/api/v1/workflows")).json()["items"] if w["slug"] == "college-record-normalizer")
    created = await client.post("/api/v1/settings/api-keys", json={
        "name": "Next.js client", "scopes": ["api.read", "workflow.run"], "expires_in_days": 30,
    })
    assert created.status_code == 201
    token = created.json()["token"]
    key_id = created.json()["item"]["id"]

    from app.main import app
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as sdk_client:
        sdk_client.headers["Authorization"] = f"Bearer {token}"
        listed = await sdk_client.get("/api/v1/workflows")
        assert listed.status_code == 200
        assert any(row["id"] == workflow["id"] for row in listed.json()["items"])
        forbidden_read = await sdk_client.get("/api/v1/articles")
        assert forbidden_read.status_code == 403
        started = await sdk_client.post(f"/api/v1/workflows/{workflow['id']}/runs", json={
            "input": {"record": {"institution_name": "API client college"}},
            "idempotency_key": "sdk-run-one",
        })
        assert started.status_code == 202
        wrong_scope = await sdk_client.post(f"/api/v1/runs/{started.json()['run']['id']}/approvals/00000000-0000-0000-0000-000000000000", json={"decision": "approve"})
        assert wrong_scope.status_code == 403
        async with session_factory()() as db:
            row = await db.get(ApiKey, uuid.UUID(key_id))
            assert row.last_used_at is not None

        rotated = await client.post(f"/api/v1/settings/api-keys/{key_id}/rotate")
        assert rotated.status_code == 200
        old_token_fails = await sdk_client.get("/api/v1/workflows")
        assert old_token_fails.status_code == 401
        sdk_client.headers["Authorization"] = f"Bearer {rotated.json()['token']}"
        assert (await sdk_client.get("/api/v1/workflows")).status_code == 200

    revoked = await client.delete(f"/api/v1/settings/api-keys/{rotated.json()['item']['id']}")
    assert revoked.status_code == 200
