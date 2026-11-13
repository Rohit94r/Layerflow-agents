from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.core.security import CSRF_COOKIE
from app.core.db import session_factory
from app.models import Automation, ModelRun, WorkflowRun
from app.services.workflows import next_automation_run, validate_graph


@pytest.mark.parametrize("graph", [
    {"start": "a", "steps": [{"id": "a", "type": "tool", "tool": "not.allowed", "next": "end"}, {"id": "end", "type": "end"}]},
    {"start": "a", "steps": [{"id": "a", "type": "condition", "input": {}, "if_true": "b", "if_false": "b"}, {"id": "b", "type": "tool", "tool": "data.merge_objects", "next": "a"}]},
    {"start": "missing", "steps": [{"id": "end", "type": "end"}]},
])
def test_workflow_validator_rejects_unknown_tools_bad_start_and_cycles(graph):
    from app.core.errors import ApiError

    with pytest.raises(ApiError):
        validate_graph(graph)


def test_calendar_automation_next_run_respects_timezone_and_dst_gap():
    from types import SimpleNamespace

    daily = SimpleNamespace(trigger_type="daily", trigger_config={"run_at_local": "09:00"}, timezone="Asia/Kolkata")
    assert next_automation_run(daily, datetime(2026, 11, 10, 5, 0, tzinfo=timezone.utc)) == datetime(2026, 11, 11, 3, 30, tzinfo=timezone.utc)
    dst_gap = SimpleNamespace(trigger_type="daily", trigger_config={"run_at_local": "02:30"}, timezone="America/New_York")
    assert next_automation_run(dst_gap, datetime(2026, 3, 8, 5, 0, tzinfo=timezone.utc)) == datetime(2026, 3, 9, 6, 30, tzinfo=timezone.utc)


@pytest.mark.asyncio
async def test_workflow_validate_endpoint_reports_graph_and_schema_errors(client, tenant):
    signed_in = await client.post("/api/v1/auth/login", json={
        "email": "owner@ten.example", "password": "correct-horse-battery",
    })
    assert signed_in.status_code == 200
    client.headers["X-CSRF-Token"] = client.cookies.get(CSRF_COOKIE)

    valid = await client.post("/api/v1/workflows/validate", json={"graph": {
        "start": "select",
        "steps": [
            {"id": "select", "type": "tool", "tool": "data.select_fields", "input": {"object": "$input.data", "fields": ["name"]}, "next": "done"},
            {"id": "done", "type": "end", "output_from": "select"},
        ],
    }})
    assert valid.status_code == 200, valid.text
    assert valid.json() == {"ok": True, "step_count": 2, "steps": [{"id": "select", "type": "tool"}, {"id": "done", "type": "end"}]}

    unknown_tool = await client.post("/api/v1/workflows/validate", json={"graph": {
        "start": "bad", "steps": [{"id": "bad", "type": "tool", "tool": "nope.missing", "next": "done"}, {"id": "done", "type": "end"}],
    }})
    assert unknown_tool.status_code == 422
    assert unknown_tool.json()["error"]["code"] == "workflow_graph_invalid"

    bad_schema = await client.post("/api/v1/workflows/validate", json={
        "graph": {"start": "done", "steps": [{"id": "done", "type": "end"}]},
        "input_schema": {"type": 5},
    })
    assert bad_schema.status_code == 422
    assert bad_schema.json()["error"]["code"] == "workflow_schema_invalid"


@pytest.mark.asyncio
async def test_tenant_installs_and_runs_education_pack(client, tenant, worker):
    signed_in = await client.post("/api/v1/auth/login", json={
        "email": "owner@ten.example", "password": "correct-horse-battery",
    })
    assert signed_in.status_code == 200
    client.headers["X-CSRF-Token"] = client.cookies.get(CSRF_COOKIE)

    packs = await client.get("/api/v1/workflow-packs")
    assert packs.status_code == 200
    assert {p["slug"] for p in packs.json()["items"]} >= {"editorial-operations", "education-catalog"}
    installed = await client.post("/api/v1/workflow-packs/education-catalog/install")
    assert installed.status_code == 201
    workflows = await client.get("/api/v1/workflows")
    workflow = next(w for w in workflows.json()["items"] if w["slug"] == "college-record-normalizer")

    result = await client.post(f"/api/v1/workflows/{workflow['id']}/runs", json={
        "idempotency_key": "college-smoke-1",
        "input": {"record": {
            "institution_name": "  Northbridge College ", "location": "Pune",
            "website": "https://northbridge.example", "programs": ["MBA", "MBA", "BBA"],
            "evidence": [{"url": "https://northbridge.example/admissions", "observed_at": "2026-11-10"}],
        }},
    })
    assert result.status_code == 202, result.text
    run_id = result.json()["run"]["id"]
    await worker.drain()
    run = await client.get(f"/api/v1/runs/{run_id}")
    assert run.status_code == 200
    assert run.json()["run"]["status"] == "completed"
    normalized = run.json()["run"]["output"]["value"]
    assert normalized["institution_name"] == "Northbridge College"
    assert normalized["programs"] == ["BBA", "MBA"]
    assert normalized["evidence"][0]["url"].endswith("/admissions")

    duplicate = await client.post(f"/api/v1/workflows/{workflow['id']}/runs", json={
        "idempotency_key": "college-smoke-1", "input": {"record": {"institution_name": "other"}},
    })
    assert duplicate.status_code == 409


@pytest.mark.asyncio
async def test_workflow_monthly_quota_and_idempotent_replay(client, tenant):
    login = await client.post("/api/v1/auth/login", json={
        "email": "owner@ten.example", "password": "correct-horse-battery",
    })
    assert login.status_code == 200
    client.headers["X-CSRF-Token"] = client.cookies.get(CSRF_COOKIE)
    await client.post("/api/v1/workflow-packs/education-catalog/install")
    workflows = await client.get("/api/v1/workflows")
    workflow = next(w for w in workflows.json()["items"] if w["slug"] == "college-record-normalizer")
    async with session_factory()() as db:
        row = await db.get(type(tenant), tenant.id)
        row.settings = {**row.settings, "commercial": {"plan": "test", "limits": {"max_monthly_workflow_runs": 1}}}
        await db.commit()
    first = await client.post(f"/api/v1/workflows/{workflow['id']}/runs", json={"idempotency_key": "quota-one", "input": {"record": {}}})
    assert first.status_code == 202
    replay = await client.post(f"/api/v1/workflows/{workflow['id']}/runs", json={"idempotency_key": "quota-one", "input": {"record": {}}})
    assert replay.status_code == 202 and replay.json()["deduplicated"] is True
    rejected = await client.post(f"/api/v1/workflows/{workflow['id']}/runs", json={"idempotency_key": "quota-two", "input": {"record": {}}})
    assert rejected.status_code == 429


@pytest.mark.asyncio
async def test_queued_workflow_can_be_cancelled_before_execution(client, tenant, worker):
    login = await client.post("/api/v1/auth/login", json={
        "email": "owner@ten.example", "password": "correct-horse-battery",
    })
    assert login.status_code == 200
    client.headers["X-CSRF-Token"] = client.cookies.get(CSRF_COOKIE)
    await client.post("/api/v1/workflow-packs/education-catalog/install")
    workflow = next(w for w in (await client.get("/api/v1/workflows")).json()["items"] if w["slug"] == "college-record-normalizer")
    queued = await client.post(f"/api/v1/workflows/{workflow['id']}/runs", json={"idempotency_key": "cancel-me", "input": {"record": {}}})
    run_id = queued.json()["run"]["id"]
    cancelled = await client.post(f"/api/v1/runs/{run_id}/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["run"]["status"] == "cancelled"
    await worker.drain()
    final = await client.get(f"/api/v1/runs/{run_id}")
    assert final.json()["run"]["status"] == "cancelled"

    editorial_install = await client.post("/api/v1/workflow-packs/editorial-operations/install")
    assert editorial_install.status_code == 201
    editorial = next(w for w in (await client.get("/api/v1/workflows")).json()["items"] if w["slug"] == "editorial-intake-normalizer")
    editorial_run = await client.post(f"/api/v1/workflows/{editorial['id']}/runs", json={
        "input": {"story": {"title": "Quarterly results", "publisher": "Example Wire", "private_field": "must not pass"}},
    })
    assert editorial_run.status_code == 202
    await worker.drain()
    editorial_result = await client.get(f"/api/v1/runs/{editorial_run.json()['run']['id']}")
    projected = editorial_result.json()["run"]["output"]["value"]
    assert projected["title"] == "Quarterly results"
    assert "private_field" not in projected


@pytest.mark.asyncio
async def test_tenant_agent_is_code_backed_enabled_and_logs_model_usage(client, tenant, worker):
    signed_in = await client.post("/api/v1/auth/login", json={
        "email": "owner@ten.example", "password": "correct-horse-battery",
    })
    assert signed_in.status_code == 200
    client.headers["X-CSRF-Token"] = client.cookies.get(CSRF_COOKIE)
    enabled = await client.post("/api/v1/agents/agent.json_transform/enable", json={})
    assert enabled.status_code == 200
    created = await client.post("/api/v1/workflows", json={
        "slug": "json-transform-test", "name": "JSON transform test",
        "input_schema": {"type": "object", "required": ["data"], "properties": {"data": {"type": "object"}}},
        "output_schema": {"type": "object"},
        "allowed_scopes": [],
        "graph": {"start": "transform", "steps": [
            {"id": "transform", "type": "agent", "agent": "agent.json_transform",
             "input": {"instruction": "Return a JSON object", "data": "$input.data", "output_schema": {"type": "object"}}, "next": "done"},
            {"id": "done", "type": "end", "output_from": "transform"},
        ]},
    })
    assert created.status_code == 201, created.text
    started = await client.post(f"/api/v1/workflows/{created.json()['id']}/runs", json={"input": {"data": {"hello": "world"}}})
    assert started.status_code == 202, started.text
    await worker.drain()
    result = await client.get(f"/api/v1/runs/{started.json()['run']['id']}")
    assert result.json()["run"]["status"] == "completed"
    async with session_factory()() as db:
        assert await db.scalar(select(ModelRun.id).where(
            ModelRun.tenant_id == tenant.id, ModelRun.agent == "agent.json_transform",
        )) is not None


@pytest.mark.asyncio
async def test_workflow_pauses_for_approval_and_resumes_pinned_run(client, tenant, worker):
    signed_in = await client.post("/api/v1/auth/login", json={
        "email": "owner@ten.example", "password": "correct-horse-battery",
    })
    assert signed_in.status_code == 200
    client.headers["X-CSRF-Token"] = client.cookies.get(CSRF_COOKIE)
    created = await client.post("/api/v1/workflows", json={
        "slug": "approval-gate-test", "name": "Approval gate test",
        "input_schema": {"type": "object"}, "output_schema": {"type": "object"},
        "graph": {"start": "review", "steps": [
            {"id": "review", "type": "approval", "input": {"summary": "review this"}, "next": "done"},
            {"id": "done", "type": "end", "output_from": "review"},
        ]},
    })
    assert created.status_code == 201, created.text
    launched = await client.post(f"/api/v1/workflows/{created.json()['id']}/runs", json={"input": {}})
    revised = await client.put(f"/api/v1/workflows/{created.json()['workflow_id']}", json={
        "slug": "approval-gate-test", "name": "Approval gate test v2",
        "input_schema": {"type": "object"}, "output_schema": {"type": "object"},
        "graph": {"start": "done", "steps": [{"id": "done", "type": "end"}]},
    })
    assert revised.status_code == 200 and revised.json()["version"] == 2
    await worker.drain()
    paused = await client.get(f"/api/v1/runs/{launched.json()['run']['id']}")
    assert paused.json()["run"]["status"] == "waiting_approval"
    approval = paused.json()["approvals"][0]
    decision = await client.post(
        f"/api/v1/runs/{launched.json()['run']['id']}/approvals/{approval['id']}",
        json={"decision": "approve", "note": "Reviewed"},
    )
    assert decision.status_code == 200
    await worker.drain()
    completed = await client.get(f"/api/v1/runs/{launched.json()['run']['id']}")
    assert completed.json()["run"]["status"] == "completed"
    assert completed.json()["run"]["workflow_version_id"] == created.json()["version_id"]


@pytest.mark.asyncio
async def test_weekly_automation_is_paused_by_default_and_dispatches_due_run(client, tenant, worker):
    signed_in = await client.post("/api/v1/auth/login", json={
        "email": "owner@ten.example", "password": "correct-horse-battery",
    })
    assert signed_in.status_code == 200
    client.headers["X-CSRF-Token"] = client.cookies.get(CSRF_COOKIE)
    await client.post("/api/v1/workflow-packs/education-catalog/install")
    workflow = next(w for w in (await client.get("/api/v1/workflows")).json()["items"] if w["slug"] == "college-record-normalizer")
    created = await client.post("/api/v1/automations", json={
        "tenant_workflow_id": workflow["id"], "name": "Daily catalog normalization",
        "trigger_type": "weekly", "run_at_local": "09:00", "weekdays": [0, 1, 2, 3, 4], "timezone": "Asia/Kolkata",
        "inputs": {"record": {"institution_name": "Example Institute"}},
    })
    assert created.status_code == 201
    assert created.json()["enabled"] is False
    resumed = await client.post(f"/api/v1/automations/{created.json()['id']}/resume")
    assert resumed.json()["enabled"] is True

    from app.core.db import session_factory, utcnow
    from app.services.workflows import dispatch_automations
    async with session_factory()() as db:
        automation = await db.get(Automation, uuid.UUID(created.json()["id"]))
        automation.next_run_at = utcnow() - timedelta(seconds=1)
        await db.commit()
        assert await dispatch_automations(db) == 1
        assert await dispatch_automations(db) == 0
    await worker.drain()
    async with session_factory()() as db:
        run = await db.scalar(select(WorkflowRun).where(WorkflowRun.tenant_id == tenant.id, WorkflowRun.trigger_type == "schedule"))
        assert run is not None and run.status == "completed"
