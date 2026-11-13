from __future__ import annotations

import uuid
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import select

from app.core.db import session_factory, utcnow
from app.core.security import CSRF_COOKIE
from app.models import Tenant, User, WebhookDelivery, WebhookSubscription


async def _sign_in(client) -> httpx.AsyncClient:
    login = await client.post("/api/v1/auth/login", json={
        "email": "owner@ten.example", "password": "correct-horse-battery",
    })
    assert login.status_code == 200, login.text
    client.headers["X-CSRF-Token"] = client.cookies.get(CSRF_COOKIE)
    return client


async def _make_operator() -> None:
    async with session_factory()() as db:
        owner = await db.scalar(select(User).where(User.email == "owner@ten.example"))
        owner.platform_role = "operator"
        await db.commit()


@pytest.mark.asyncio
async def test_onboarding_checklist_persists_and_activates(client, tenant):
    await _sign_in(client)
    initial = await client.get("/api/v1/settings/onboarding")
    assert initial.status_code == 200, initial.text
    body = initial.json()
    assert {item["key"] for item in body["items"]} >= {"workspace_profile", "first_workflow", "first_run"}
    assert body["activated"] is False

    updated = await client.put("/api/v1/settings/onboarding", json={"completed": {"brand": True}, "dismissed": False})
    assert updated.status_code == 200, updated.text
    brand = next(item for item in updated.json()["items"] if item["key"] == "brand")
    assert brand["complete"] is True

    activated = await client.post("/api/v1/settings/onboarding/activate")
    assert activated.status_code == 200, activated.text
    assert activated.json()["activated"] is True
    assert activated.json()["dismissed"] is True

    rejected = await client.put("/api/v1/settings/onboarding", json={"completed": {"not-a-step": True}})
    assert rejected.status_code == 400


@pytest.mark.asyncio
async def test_model_policy_validates_persists_and_blocks_models(client, tenant):
    await _sign_in(client)
    defaults = await client.get("/api/v1/settings/model-policy")
    assert defaults.status_code == 200, defaults.text

    invalid = await client.put("/api/v1/settings/model-policy", json={
        "allowed_models": ["mock-writer"], "denied_models": ["mock-writer"],
    })
    assert invalid.status_code == 422

    saved = await client.put("/api/v1/settings/model-policy", json={
        "allowed_models": ["mock-writer", "mock-fast"], "denied_models": [], "allowed_providers": [],
        "default_model": "mock-fast", "max_tokens_per_run": 64,
    })
    assert saved.status_code == 200, saved.text
    assert saved.json()["policy"]["default_model"] == "mock-fast"
    assert saved.json()["policy"]["max_tokens_per_run"] == 64

    blocked = await client.post("/api/v1/settings/models", json={"agents": {"writer": {"model": "forbidden-model"}}})
    assert blocked.status_code == 403
    assert blocked.json()["error"]["code"] == "model_not_allowed"


@pytest.mark.asyncio
async def test_agent_runtime_enforces_workspace_model_policy(client, tenant, worker):
    await _sign_in(client)
    enabled = await client.post("/api/v1/agents/agent.json_transform/enable", json={})
    assert enabled.status_code == 200, enabled.text
    created = await client.post("/api/v1/workflows", json={
        "slug": "policy-transform", "name": "Policy transform",
        "input_schema": {"type": "object", "required": ["data"], "properties": {"data": {"type": "object"}}},
        "output_schema": {"type": "object"},
        "allowed_scopes": [],
        "graph": {"start": "transform", "steps": [
            {"id": "transform", "type": "agent", "agent": "agent.json_transform",
             "input": {"instruction": "Return a JSON object", "data": "$input.data"}, "next": "done"},
            {"id": "done", "type": "end", "output_from": "transform"},
        ]},
    })
    assert created.status_code == 201, created.text
    policy = await client.put("/api/v1/settings/model-policy", json={"allowed_models": ["only-this-model"]})
    assert policy.status_code == 200, policy.text
    started = await client.post(f"/api/v1/workflows/{created.json()['id']}/runs", json={"input": {"data": {"hello": "world"}}})
    assert started.status_code == 202, started.text
    await worker.drain()
    result = await client.get(f"/api/v1/runs/{started.json()['run']['id']}")
    assert result.json()["run"]["status"] == "failed"
    assert "model_not_allowed" in (result.json()["run"]["error"] or "") or "not in the workspace allow-list" in (result.json()["run"]["error"] or "")


@pytest.mark.asyncio
async def test_mcp_jsonrpc_lists_tools_and_starts_workflow_with_api_key(client, tenant, worker):
    await _sign_in(client)
    installed = await client.post("/api/v1/workflow-packs/education-catalog/install")
    assert installed.status_code == 201, installed.text
    workflow = next(
        item for item in (await client.get("/api/v1/workflows")).json()["items"]
        if item["slug"] == "college-record-normalizer"
    )
    key = await client.post("/api/v1/settings/api-keys", json={
        "name": "mcp test", "scopes": ["api.read", "workflow.run"],
    })
    assert key.status_code == 201, key.text
    token = key.json()["token"]

    from app.main import app

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver",
                                 headers={"Authorization": f"Bearer {token}"}) as mcp:
        init = await mcp.post("/api/v1/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        assert init.status_code == 200, init.text
        assert init.json()["result"]["serverInfo"]["name"] == "layerflow-agents"

        listed = await mcp.post("/api/v1/mcp", json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        assert listed.status_code == 200
        names = {tool["name"] for tool in listed.json()["result"]["tools"]}
        assert {"list_workflows", "start_workflow", "get_run"} <= names

        called = await mcp.post("/api/v1/mcp", json={
            "jsonrpc": "2.0", "id": 3, "method": "tools/call",
            "params": {"name": "start_workflow", "arguments": {
                "workflow_id": workflow["id"], "idempotency_key": "mcp-smoke-1",
                "input": {"record": {"institution_name": "MCP College", "programs": ["MBA"]}},
            }},
        })
        assert called.status_code == 200, called.text
        run = called.json()["result"]["structuredContent"]["run"]
        assert run["status"] == "queued"
        assert run["trigger_type"] == "mcp"

        replay = await mcp.post("/api/v1/mcp", json={
            "jsonrpc": "2.0", "id": 4, "method": "tools/call",
            "params": {"name": "start_workflow", "arguments": {
                "workflow_id": workflow["id"], "idempotency_key": "mcp-smoke-1",
                "input": {"record": {"institution_name": "MCP College", "programs": ["MBA"]}},
            }},
        })
        assert replay.json()["result"]["structuredContent"]["deduplicated"] is True

    await worker.drain()
    final = await client.get(f"/api/v1/runs/{run['id']}")
    assert final.json()["run"]["status"] == "completed"

    limited = await client.post("/api/v1/settings/api-keys", json={"name": "read only", "scopes": ["api.read"]})
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver",
                                 headers={"Authorization": f"Bearer {limited.json()['token']}"}) as mcp:
        denied = await mcp.post("/api/v1/mcp", json={
            "jsonrpc": "2.0", "id": 5, "method": "tools/call",
            "params": {"name": "start_workflow", "arguments": {"workflow_id": workflow["id"], "input": {"record": {}}}},
        })
        assert denied.status_code == 200
        assert denied.json()["error"]["data"]["code"] == "api_key_scope_denied"


@pytest.mark.asyncio
async def test_operator_health_metrics_dead_letter_retention_and_support_access(client, tenant):
    await _sign_in(client)
    await _make_operator()

    save = await client.put("/api/v1/settings/retention", json={
        "audit_days": 30, "job_days": 7, "model_run_output_days": 30,
        "feed_item_days": 7, "webhook_delivery_days": 7,
    })
    assert save.status_code == 200, save.text
    loaded = await client.get("/api/v1/settings/retention")
    assert loaded.json()["retention"]["webhook_delivery_days"] == 7

    async with session_factory()() as db:
        subscription = WebhookSubscription(
            tenant_id=tenant.id, name="retention test", url="https://example.com/hook",
            secret_encrypted="x", events=["workflow.completed"], enabled=True,
        )
        db.add(subscription)
        await db.flush()
        db.add(WebhookDelivery(
            tenant_id=tenant.id, subscription_id=subscription.id, event_type="workflow.completed",
            event_id="old-event", idempotency_key="old-event", payload={}, status="delivered",
            created_at=utcnow() - timedelta(days=30),
        ))
        await db.commit()

    retention = await client.post(f"/api/v1/platform/tenants/{tenant.id}/retention/run")
    assert retention.status_code == 200, retention.text
    assert retention.json()["result"]["webhook_deliveries_pruned"] == 1

    health = await client.get("/api/v1/platform/health")
    assert health.status_code == 200, health.text
    assert "queue" in health.json() and "workers" in health.json()

    metrics = await client.get("/api/v1/platform/metrics")
    assert metrics.status_code == 200, metrics.text
    assert "ledger_month" in metrics.json()

    dead = await client.get("/api/v1/platform/jobs/dead-letter")
    assert dead.status_code == 200, dead.text
    assert isinstance(dead.json()["items"], list)

    grant = await client.post(f"/api/v1/platform/tenants/{tenant.id}/support-access", json={
        "reason": "Customer reported a workflow failure", "duration_minutes": 30,
    })
    assert grant.status_code == 200, grant.text
    token = grant.json()["token"]
    read = await client.get(f"/api/v1/platform/support-access/{token}")
    assert read.status_code == 200, read.text
    assert read.json()["scope"] == "read-only"
    assert read.json()["tenant"]["slug"] == tenant.slug

    tampered = await client.get(f"/api/v1/platform/support-access/{token[:-2]}xx")
    assert tampered.status_code == 403
