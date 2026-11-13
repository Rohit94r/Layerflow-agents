from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.core.db import session_factory
from app.core.security import CSRF_COOKIE, decrypt_secret, encrypt_secret
from app.models import Job, WebhookDelivery, WebhookSubscription
from app.services import webhooks
from app.queue.jobs import RetryableError


@pytest.mark.asyncio
async def test_webhook_subscription_is_write_only_and_delivery_is_idempotent(client, tenant, monkeypatch):
    async def allow_public(_url):
        return None

    monkeypatch.setattr("app.routers.webhooks.validate_outbound_url", allow_public)
    login = await client.post("/api/v1/auth/login", json={"email": "owner@ten.example", "password": "correct-horse-battery"})
    assert login.status_code == 200
    client.headers["X-CSRF-Token"] = client.cookies.get(CSRF_COOKIE)
    created = await client.post("/api/v1/settings/webhooks", json={
        "name": "Product backend", "url": "https://hooks.customer.example/layerflow",
        "events": ["workflow.completed"],
    })
    assert created.status_code == 201, created.text
    secret = created.json()["signing_secret"]
    async with session_factory()() as db:
        subscription = await db.get(WebhookSubscription, uuid.UUID(created.json()["id"]))
        assert subscription.secret_encrypted != secret
        assert decrypt_secret(subscription.secret_encrypted) == secret
        assert await webhooks.emit_webhook_event(db, tenant_id=tenant.id, event_type="workflow.completed",
            event_id="run-1", payload={"run_id": "run-1", "status": "completed"}) == 1
        await db.commit()
    async with session_factory()() as db:
        assert await webhooks.emit_webhook_event(db, tenant_id=tenant.id, event_type="workflow.completed",
            event_id="run-1", payload={"run_id": "run-1", "status": "completed"}) == 0
        await db.commit()
    listed = await client.get("/api/v1/settings/webhooks")
    assert listed.status_code == 200
    assert "signing_secret" not in listed.json()["items"][0]
    deliveries = await client.get("/api/v1/settings/webhooks/deliveries")
    assert len(deliveries.json()["items"]) == 1
    async with session_factory()() as db:
        assert await db.scalar(select(Job.id).where(Job.type == "webhook_delivery", Job.tenant_id == tenant.id)) is not None


@pytest.mark.asyncio
async def test_webhook_delivery_signs_exact_body_and_records_success(tenant, monkeypatch):
    async def allow_public(_url):
        return None

    monkeypatch.setattr(webhooks, "validate_outbound_url", allow_public)
    sent = {}

    class FakeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def post(self, url, *, content, headers):
            sent.update(url=url, content=content, headers=headers)
            return SimpleNamespace(status_code=204)

    monkeypatch.setattr(webhooks.httpx, "AsyncClient", lambda **_kwargs: FakeClient())
    async with session_factory()() as db:
        subscription = WebhookSubscription(tenant_id=tenant.id, name="Test", url="https://public.example/hook",
            secret_encrypted=encrypt_secret("unit-signing-key"), events=["workflow.completed"], enabled=True)
        db.add(subscription)
        await db.flush()
        delivery = WebhookDelivery(tenant_id=tenant.id, subscription_id=subscription.id,
            event_type="workflow.completed", event_id="run-2", idempotency_key="workflow.completed:run-2",
            payload={"id": "run-2", "type": "workflow.completed", "data": {"ok": True}}, status="queued")
        db.add(delivery)
        await db.commit()
        delivery_id = delivery.id

    result = await webhooks.deliver_webhook(delivery_id, tenant.id)
    assert result["status"] == "delivered"
    signature = hmac.new(b"unit-signing-key", sent["headers"]["X-LayerFlow-Timestamp"].encode() + b"." + sent["content"], hashlib.sha256).hexdigest()
    assert sent["headers"]["X-LayerFlow-Signature"] == f"sha256={signature}"
    assert json.loads(sent["content"])["id"] == "run-2"
    async with session_factory()() as db:
        row = await db.get(WebhookDelivery, delivery_id)
        assert row.status == "delivered" and row.response_status == 204 and row.attempts == 1


@pytest.mark.asyncio
async def test_webhook_delivery_marks_5xx_for_durable_retry(tenant, monkeypatch):
    async def allow_public(_url):
        return None

    monkeypatch.setattr(webhooks, "validate_outbound_url", allow_public)

    class FakeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def post(self, *_args, **_kwargs):
            return SimpleNamespace(status_code=503)

    monkeypatch.setattr(webhooks.httpx, "AsyncClient", lambda **_kwargs: FakeClient())
    async with session_factory()() as db:
        subscription = WebhookSubscription(tenant_id=tenant.id, name="Retry", url="https://public.example/hook",
            secret_encrypted=encrypt_secret("retry-secret"), events=["workflow.failed"], enabled=True)
        db.add(subscription)
        await db.flush()
        delivery = WebhookDelivery(tenant_id=tenant.id, subscription_id=subscription.id,
            event_type="workflow.failed", event_id="run-3", idempotency_key="workflow.failed:run-3",
            payload={"id": "run-3", "type": "workflow.failed"}, status="queued")
        db.add(delivery)
        await db.commit()
        delivery_id = delivery.id
    with pytest.raises(RetryableError):
        await webhooks.deliver_webhook(delivery_id, tenant.id)
    async with session_factory()() as db:
        row = await db.get(WebhookDelivery, delivery_id)
        assert row.status == "retrying" and row.response_status == 503 and row.attempts == 1
