from __future__ import annotations

import uuid

import pytest

from app.core.db import session_factory, utcnow
from app.core.security import CSRF_COOKIE
from app.models import Automation
from app.services.workflows import dispatch_automations, dispatch_record_change


async def _sign_in(client):
    login = await client.post("/api/v1/auth/login", json={
        "email": "owner@ten.example", "password": "correct-horse-battery",
    })
    assert login.status_code == 200, login.text
    client.headers["X-CSRF-Token"] = client.cookies.get(CSRF_COOKIE)


async def _workflow(client, *, slug: str, input_schema: dict, object_path: str = "$input.record",
                    fields: list[str] | None = None) -> dict:
    created = await client.post("/api/v1/workflows", json={
        "slug": slug, "name": slug.replace("-", " ").title(),
        "input_schema": input_schema,
        "output_schema": {"type": "object"},
        "allowed_scopes": ["workflow.data.read"],
        "graph": {"start": "project", "steps": [
            {"id": "project", "type": "tool", "tool": "data.select_fields",
             "input": {"object": object_path, "fields": fields or ["id", "name"]}, "next": "end"},
            {"id": "end", "type": "end", "output_from": "project"},
        ]},
    })
    assert created.status_code == 201, created.text
    return created.json()


async def _automation(client, payload: dict) -> dict:
    created = await client.post("/api/v1/automations", json=payload)
    assert created.status_code == 201, created.text
    resumed = await client.post(f"/api/v1/automations/{created.json()['id']}/resume")
    assert resumed.status_code == 200, resumed.text
    return created.json()


@pytest.mark.asyncio
async def test_record_change_automation_fires_tenant_scoped_trigger(client, tenant, worker):
    await _sign_in(client)
    receiver = await _workflow(client, slug="record-receiver", input_schema={
        "type": "object", "required": ["record"], "properties": {"record": {"type": "object"}},
    })
    await _automation(client, {
        "tenant_workflow_id": receiver["id"], "name": "Knowledge created receiver",
        "trigger_type": "record_change", "record_type": "knowledge_document",
        "record_actions": ["created"], "timezone": "UTC", "inputs": {},
    })

    async with session_factory()() as db:
        dispatched = await dispatch_record_change(
            db, tenant_id=tenant.id, record_type="knowledge_document", action="created",
            record={"id": "doc-123", "name": "Executed contract"},
        )
        await db.commit()
    assert dispatched == 1

    await worker.drain()
    runs = (await client.get("/api/v1/runs")).json()["items"]
    triggered = next(run for run in runs if run["trigger_type"] == "record_change")
    assert triggered["status"] == "completed"
    assert triggered["input"]["record"]["id"] == "doc-123"
    assert triggered["input"]["change"] == {"record_type": "knowledge_document", "action": "created"}
    assert triggered["output"]["value"] == {"id": "doc-123", "name": "Executed contract"}


@pytest.mark.asyncio
async def test_workflow_completed_automation_chains_runs(client, tenant, worker):
    await _sign_in(client)
    source = await _workflow(client, slug="source-workflow", input_schema={
        "type": "object", "required": ["record"], "properties": {"record": {"type": "object"}},
    })
    target = await _workflow(client, slug="completion-target", input_schema={
        "type": "object", "required": ["workflow_run"],
        "properties": {"workflow_run": {"type": "object"}},
    }, object_path="$input.workflow_run", fields=["id"])
    await _automation(client, {
        "tenant_workflow_id": target["id"], "name": "After source completes",
        "trigger_type": "workflow_completed", "source_workflow_id": source["id"],
        "timezone": "UTC", "inputs": {},
    })

    started = await client.post(f"/api/v1/workflows/{source['id']}/runs", json={
        "idempotency_key": "source-chain-1", "input": {"record": {"id": "source-1", "name": "Upstream"}},
    })
    assert started.status_code == 202, started.text
    await worker.drain()

    runs = (await client.get("/api/v1/runs")).json()["items"]
    source_run = next(run for run in runs if run["id"] == started.json()["run"]["id"])
    assert source_run["status"] == "completed"
    chained = next(run for run in runs if run["trigger_type"] == "workflow_completed")
    assert chained["status"] == "completed"
    assert chained["input"]["workflow_run"]["id"] == source_run["id"]
    assert chained["input"]["workflow_run"]["workflow_id"] == source["id"]
    assert chained["output"]["value"]["id"] == source_run["id"]


@pytest.mark.asyncio
async def test_poll_automation_gets_next_run_and_dispatches(client, tenant, worker):
    await _sign_in(client)
    workflow = await _workflow(client, slug="poll-workflow", input_schema={
        "type": "object", "required": ["record"], "properties": {"record": {"type": "object"}},
    })
    automation = await _automation(client, {
        "tenant_workflow_id": workflow["id"], "name": "Polling receiver",
        "trigger_type": "poll", "interval_minutes": 5, "timezone": "UTC",
        "inputs": {"record": {"id": "poll-1", "name": "Polled"}},
    })
    listing = (await client.get("/api/v1/automations")).json()["items"]
    row = next(item for item in listing if item["id"] == automation["id"])
    assert row["trigger_type"] == "poll"
    assert row["next_run_at"]

    # Force the poll due and dispatch through the scheduler path.
    async with session_factory()() as db:
        stored = await db.get(Automation, uuid.UUID(automation["id"]))
        stored.next_run_at = utcnow()
        await db.commit()

    async with session_factory()() as db:
        assert await dispatch_automations(db) >= 1
    await worker.drain()
    runs = (await client.get("/api/v1/runs")).json()["items"]
    assert any(run["trigger_type"] == "schedule" and run["status"] == "completed" for run in runs)
