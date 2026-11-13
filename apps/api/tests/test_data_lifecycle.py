from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.core.security import CSRF_COOKIE
from app.core.db import session_factory
from app.core.security import hash_password
from app.models import Tenant, TenantDeletionRequest, TenantMembership, User


@pytest.mark.asyncio
async def test_workspace_export_is_scoped_and_excludes_authentication_secrets(client, tenant):
    login = await client.post("/api/v1/auth/login", json={
        "email": "owner@ten.example", "password": "correct-horse-battery",
    })
    assert login.status_code == 200
    client.headers["X-CSRF-Token"] = client.cookies.get(CSRF_COOKIE)
    exported = await client.get("/api/v1/settings/export")
    assert exported.status_code == 200, exported.text[:500]
    assert exported.headers["content-disposition"].endswith('layerflow-ten-export.json"')
    payload = exported.json()
    assert payload["tenant"]["id"] == str(tenant.id)
    users = payload["tables"]["users"]
    assert any(user["email"] == "owner@ten.example" for user in users)
    assert all("password_hash" not in user for user in users)
    assert "sessions" not in payload["tables"]
    assert "integration_secrets" not in payload["tables"] or all(
        "value_encrypted" not in row for row in payload["tables"]["integration_secrets"]
    )


@pytest.mark.asyncio
async def test_requested_workspace_purge_preserves_shared_member_and_audit_record(client, tenant):
    async with session_factory()() as db:
        ops_tenant = Tenant(slug="ops-workspace", name="Ops", timezone="UTC", settings={})
        db.add(ops_tenant)
        await db.flush()
        operator = User(tenant_id=ops_tenant.id, email="operator@ops.example", name="Operator",
                        password_hash=hash_password("operator-test-password"), role="owner", platform_role="operator")
        db.add(operator)
        await db.flush()
        db.add(TenantMembership(tenant_id=ops_tenant.id, user_id=operator.id, role="owner", active=True))
        shared = await db.scalar(select(User).where(User.email == "reviewer@ten.example"))
        db.add(TenantMembership(tenant_id=ops_tenant.id, user_id=shared.id, role="viewer", active=True))
        await db.commit()

    await client.post("/api/v1/auth/login", json={"email": "owner@ten.example", "password": "correct-horse-battery"})
    client.headers["X-CSRF-Token"] = client.cookies.get(CSRF_COOKIE)
    requested = await client.post("/api/v1/settings/deletion-request")
    assert requested.status_code == 202, requested.text
    deletion_id = requested.json()["id"]

    client.cookies.clear()
    client.headers.pop("X-CSRF-Token", None)
    login = await client.post("/api/v1/auth/login", json={"email": "operator@ops.example", "password": "operator-test-password"})
    assert login.status_code == 200
    client.headers["X-CSRF-Token"] = client.cookies.get(CSRF_COOKIE)
    wrong = await client.post(f"/api/v1/platform/deletion-requests/{deletion_id}/purge", json={"confirm_slug": "wrong"})
    assert wrong.status_code == 400
    purged = await client.post(f"/api/v1/platform/deletion-requests/{deletion_id}/purge", json={"confirm_slug": tenant.slug})
    assert purged.status_code == 200, purged.text
    async with session_factory()() as db:
        assert await db.get(Tenant, tenant.id) is None
        request = await db.get(TenantDeletionRequest, uuid.UUID(deletion_id))
        assert request.status == "completed"
        shared_after = await db.scalar(select(User).where(User.email == "reviewer@ten.example"))
        assert shared_after is not None and shared_after.tenant_id == ops_tenant.id
        assert await db.scalar(select(TenantMembership.id).where(
            TenantMembership.user_id == shared_after.id, TenantMembership.tenant_id == ops_tenant.id,
        )) is not None
