from __future__ import annotations

import pytest
from sqlalchemy import select

from app.core.db import session_factory
from app.core.security import CSRF_COOKIE
from app.models import User


@pytest.mark.asyncio
async def test_usage_view_limits_and_operator_access(client, tenant):
    login = await client.post("/api/v1/auth/login", json={
        "email": "owner@ten.example", "password": "correct-horse-battery",
    })
    assert login.status_code == 200
    client.headers["X-CSRF-Token"] = client.cookies.get(CSRF_COOKIE)

    usage = await client.get("/api/v1/usage")
    assert usage.status_code == 200
    assert usage.json()["usage"]["active_users"] == 2
    denied = await client.get("/api/v1/platform/operations")
    assert denied.status_code == 403

    async with session_factory()() as db:
        owner = await db.scalar(select(User).where(User.email == "owner@ten.example"))
        owner.platform_role = "operator"
        await db.commit()
    configured = await client.put("/api/v1/platform/tenants/" + str(tenant.id) + "/limits", json={
        "plan": "pilot", "max_monthly_workflow_runs": 20, "max_concurrent_workflows": 2,
        "max_active_users": 5, "max_scheduled_automations": 3, "max_monthly_model_tokens": 50000,
        "max_knowledge_bytes": 100000,
    })
    assert configured.status_code == 200, configured.text
    operations = await client.get("/api/v1/platform/operations")
    assert operations.status_code == 200, operations.text
    row = next(item for item in operations.json()["tenants"] if item["tenant_id"] == str(tenant.id))
    assert row["plan"] == "pilot"
    assert row["limits"]["max_monthly_workflow_runs"] == 20
