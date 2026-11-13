"""Tenant outbound webhook subscriptions and delivery history."""

from __future__ import annotations

import secrets
import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import audit
from app.core.db import utcnow
from app.core.deps import Principal, ROLE_ADMIN, current_principal, get_db, require
from app.core.errors import ApiError, not_found
from app.core.security import encrypt_secret
from app.models import WebhookDelivery, WebhookSubscription
from app.schemas import WebhookSubscriptionIn
from app.services.egress import UnsafeDestination, validate_outbound_url

router = APIRouter(prefix="/settings/webhooks", tags=["webhooks"])


@router.post("", status_code=201)
async def create_subscription(body: WebhookSubscriptionIn,
                              principal: Principal = Depends(require(ROLE_ADMIN)), db: AsyncSession = Depends(get_db)):
    url = str(body.url)
    if not url.startswith("https://"):
        raise ApiError(422, "webhook_https_required", "Webhook receivers must use HTTPS")
    try:
        await validate_outbound_url(url)
    except UnsafeDestination as exc:
        raise ApiError(422, "unsafe_webhook_url", str(exc)) from exc
    secret = secrets.token_urlsafe(32)
    row = WebhookSubscription(tenant_id=principal.tenant_id, name=body.name, url=url,
                              secret_encrypted=encrypt_secret(secret), events=sorted(set(body.events)), enabled=True)
    db.add(row)
    await db.flush()
    audit(db, tenant_id=principal.tenant_id, actor_type="user", actor_id=principal.user.id,
          action="webhook.create", entity="webhook_subscription", entity_id=row.id,
          detail={"name": row.name, "events": row.events})
    await db.commit()
    return {"id": str(row.id), "name": row.name, "url": row.url, "events": row.events,
            "enabled": row.enabled, "signing_secret": secret}


@router.get("")
async def list_subscriptions(principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(WebhookSubscription).where(
        WebhookSubscription.tenant_id == principal.tenant_id,
    ).order_by(WebhookSubscription.created_at.desc()))).scalars()
    return {"items": [{"id": str(row.id), "name": row.name, "url": row.url, "events": row.events,
                       "enabled": row.enabled, "last_delivered_at": row.last_delivered_at.isoformat() if row.last_delivered_at else None,
                       "created_at": row.created_at.isoformat()} for row in rows]}


@router.delete("/{subscription_id}")
async def revoke_subscription(subscription_id: str, principal: Principal = Depends(require(ROLE_ADMIN)), db: AsyncSession = Depends(get_db)):
    try:
        sid = uuid.UUID(subscription_id)
    except ValueError as exc:
        raise not_found("webhook subscription") from exc
    row = (await db.execute(select(WebhookSubscription).where(
        WebhookSubscription.id == sid, WebhookSubscription.tenant_id == principal.tenant_id,
    ))).scalar_one_or_none()
    if row is None:
        raise not_found("webhook subscription")
    row.enabled = False
    audit(db, tenant_id=principal.tenant_id, actor_type="user", actor_id=principal.user.id,
          action="webhook.revoke", entity="webhook_subscription", entity_id=row.id)
    await db.commit()
    return {"id": str(row.id), "enabled": False, "revoked_at": utcnow().isoformat()}


@router.get("/deliveries")
async def list_deliveries(principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(WebhookDelivery).where(
        WebhookDelivery.tenant_id == principal.tenant_id,
    ).order_by(WebhookDelivery.created_at.desc()).limit(200))).scalars()
    return {"items": [{"id": str(row.id), "subscription_id": str(row.subscription_id),
                       "event_type": row.event_type, "event_id": row.event_id, "status": row.status,
                       "attempts": row.attempts, "response_status": row.response_status,
                       "last_error": row.last_error, "created_at": row.created_at.isoformat(),
                       "delivered_at": row.delivered_at.isoformat() if row.delivered_at else None} for row in rows]}
