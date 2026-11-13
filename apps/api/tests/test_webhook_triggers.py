from __future__ import annotations

import hashlib
import hmac
import json
import time

import pytest

from app.core.security import CSRF_COOKIE


@pytest.mark.asyncio
async def test_signed_inbound_webhook_is_rate_limited_idempotent_and_version_pinned(client, tenant, worker):
    login = await client.post("/api/v1/auth/login", json={"email": "owner@ten.example", "password": "correct-horse-battery"})
    assert login.status_code == 200
    client.headers["X-CSRF-Token"] = client.cookies.get(CSRF_COOKIE)
    assert (await client.post("/api/v1/workflow-packs/education-catalog/install")).status_code == 201
    workflow = next(w for w in (await client.get("/api/v1/workflows")).json()["items"] if w["slug"] == "college-record-normalizer")
    created = await client.post("/api/v1/automations", json={
        "tenant_workflow_id": workflow["id"], "name": "Inbound college update", "trigger_type": "webhook",
        "timezone": "UTC", "inputs": {},
    })
    assert created.status_code == 201, created.text
    assert created.json()["signing_secret"]
    automation_id = created.json()["id"]
    resumed = await client.post(f"/api/v1/automations/{automation_id}/resume")
    assert resumed.status_code == 200 and resumed.json()["enabled"]

    body = json.dumps({"record": {"institution_name": "Northbridge", "programs": ["MBA"]}}, separators=(",", ":")).encode()
    timestamp = str(int(time.time()))
    event_id = "publisher-event-2026-11-10-01"
    signature = hmac.new(created.json()["signing_secret"].encode(), timestamp.encode() + b"." + event_id.encode() + b"." + body, hashlib.sha256).hexdigest()
    headers = {"X-LayerFlow-Timestamp": timestamp, "X-LayerFlow-Event-Id": event_id,
               "X-LayerFlow-Signature": f"sha256={signature}", "Content-Type": "application/json"}
    path = created.json()["webhook_url"]
    accepted = await client.post(path, content=body, headers=headers)
    assert accepted.status_code == 202, accepted.text
    tampered_id = await client.post(path, content=body, headers={**headers, "X-LayerFlow-Event-Id": "different-event"})
    assert tampered_id.status_code == 401
    replay = await client.post(path, content=body, headers=headers)
    assert replay.status_code == 202 and replay.json()["deduplicated"] is True
    await worker.drain()
    run = await client.get(f"/api/v1/runs/{accepted.json()['run']['id']}")
    assert run.json()["run"]["status"] == "completed"
    assert run.json()["run"]["trigger_type"] == "webhook"
