"""Durable, tenant-scoped webhook events with HMAC signatures and queue retries."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
import uuid
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import session_factory, utcnow
from app.core.security import decrypt_secret
from app.models import Tenant, WebhookDelivery, WebhookSubscription
from app.queue import jobs as queue
from app.services.egress import UnsafeDestination, validate_outbound_url


async def emit_webhook_event(db: AsyncSession, *, tenant_id: uuid.UUID, event_type: str,
                             event_id: str, payload: dict[str, Any]) -> int:
    subscriptions = (await db.execute(select(WebhookSubscription).where(
        WebhookSubscription.tenant_id == tenant_id, WebhookSubscription.enabled.is_(True),
    ))).scalars().all()
    created = 0
    for subscription in subscriptions:
        if event_type not in subscription.events:
            continue
        key = f"{event_type}:{event_id}"
        existing = await db.scalar(select(WebhookDelivery.id).where(
            WebhookDelivery.subscription_id == subscription.id,
            WebhookDelivery.idempotency_key == key,
        ))
        if existing:
            continue
        delivery = WebhookDelivery(
            tenant_id=tenant_id, subscription_id=subscription.id, event_type=event_type,
            event_id=event_id, idempotency_key=key,
            payload={"id": event_id, "type": event_type, "created_at": utcnow().isoformat(), "data": payload},
            status="queued",
        )
        db.add(delivery)
        await db.flush()
        await queue.enqueue(db, tenant_id=tenant_id, type="webhook_delivery",
            payload={"delivery_id": str(delivery.id)}, dedupe_key=f"webhook:{delivery.id}")
        created += 1
    return created


async def deliver_webhook(delivery_id: uuid.UUID, tenant_id: uuid.UUID) -> dict[str, Any]:
    async with session_factory()() as db:
        delivery = await db.get(WebhookDelivery, delivery_id)
        if delivery is None or delivery.tenant_id != tenant_id:
            raise queue.PermanentError("Webhook delivery does not belong to this workspace")
        if delivery.status == "delivered":
            return {"delivery_id": str(delivery.id), "status": "delivered", "deduplicated": True}
        subscription = await db.get(WebhookSubscription, delivery.subscription_id)
        tenant = await db.get(Tenant, tenant_id)
        if subscription is None or subscription.tenant_id != tenant_id or not subscription.enabled or tenant is None or tenant.status != "active":
            raise queue.PermanentError("Webhook subscription is disabled or unavailable")
        target = subscription.url
        secret = decrypt_secret(subscription.secret_encrypted)
        event_payload = delivery.payload
        delivery.status = "delivering"
        delivery.attempts += 1
        await db.commit()
    if not secret:
        raise queue.PermanentError("Webhook signing secret cannot be decrypted")
    try:
        await validate_outbound_url(target)
    except UnsafeDestination as exc:
        raise queue.PermanentError(f"Unsafe webhook destination: {exc}") from exc

    body = json.dumps(event_payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    timestamp = str(int(time.time()))
    signature_input = timestamp.encode() + b"." + body
    signature = hmac.new(secret.encode(), signature_input, hashlib.sha256).hexdigest()
    headers = {
        "Content-Type": "application/json",
        "X-LayerFlow-Event": delivery.event_type,
        "X-LayerFlow-Delivery": str(delivery.id),
        "X-LayerFlow-Timestamp": timestamp,
        "X-LayerFlow-Signature": f"sha256={signature}",
        "Idempotency-Key": delivery.idempotency_key,
    }
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=False) as client:
            response = await client.post(target, content=body, headers=headers)
    except httpx.HTTPError as exc:
        async with session_factory()() as db:
            row = await db.get(WebhookDelivery, delivery_id)
            if row is not None and row.tenant_id == tenant_id:
                row.status = "retrying"
                row.last_error = f"Transport error: {exc.__class__.__name__}"[:500]
                await db.commit()
        raise queue.RetryableError(f"Webhook transport failed: {exc.__class__.__name__}") from exc

    async with session_factory()() as db:
        row = await db.get(WebhookDelivery, delivery_id)
        subscription = await db.get(WebhookSubscription, row.subscription_id) if row else None
        if row is None or row.tenant_id != tenant_id:
            raise queue.PermanentError("Webhook delivery was removed during dispatch")
        row.response_status = response.status_code
        if 200 <= response.status_code < 300:
            row.status = "delivered"
            row.delivered_at = utcnow()
            row.last_error = None
            if subscription and subscription.tenant_id == tenant_id:
                subscription.last_delivered_at = row.delivered_at
            await db.commit()
            return {"delivery_id": str(row.id), "status": row.status, "response_status": response.status_code}
        row.status = "retrying" if response.status_code == 429 or response.status_code >= 500 else "failed"
        row.last_error = f"Receiver returned HTTP {response.status_code}"
        await db.commit()
        if row.status == "retrying":
            raise queue.RetryableError(row.last_error)
        raise queue.PermanentError(row.last_error)
