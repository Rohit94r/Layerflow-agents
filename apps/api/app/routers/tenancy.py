"""Tenant lifecycle, membership administration, and one-time invitations."""

from __future__ import annotations

import secrets
import uuid
from datetime import timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import audit
from app.core.db import utcnow
from app.core.deps import Principal, ROLE_ADMIN, current_principal, get_db, require, require_platform_operator
from app.core.errors import ApiError, bad_request, conflict, not_found
from app.core.security import hash_password, hash_token, verify_password
from app.models import (
    ApiKey, Automation, Invitation, Tenant, TenantMembership, TenantPackInstallation, TenantWorkflow, User,
    WebhookSubscription, WorkflowRun,
)
from app.schemas import InvitationAcceptIn, InvitationCreateIn, OnboardingIn, TenantCreateIn, TenantStatusIn
from app.serializers import tenant_out, user_out

router = APIRouter(tags=["tenancy"])
OWNER = "owner"
MEMBER_ROLES = {"admin", "editor", "reviewer", "viewer"}


def _invitation_out(row: Invitation) -> dict:
    return {
        "id": str(row.id), "email": row.email, "role": row.role,
        "expires_at": row.expires_at.isoformat(), "accepted": row.accepted_at is not None,
        "revoked": row.revoked_at is not None,
    }


async def _create_invitation(db: AsyncSession, *, tenant: Tenant, email: str, role: str, actor: Principal) -> dict:
    user_limit = (((tenant.settings or {}).get("commercial") or {}).get("limits") or {}).get("max_active_users")
    if user_limit is not None:
        active_members = int(await db.scalar(select(func.count()).select_from(TenantMembership).where(
            TenantMembership.tenant_id == tenant.id, TenantMembership.active.is_(True),
        )) or 0)
        pending_invites = int(await db.scalar(select(func.count()).select_from(Invitation).where(
            Invitation.tenant_id == tenant.id, Invitation.accepted_at.is_(None),
            Invitation.revoked_at.is_(None), Invitation.expires_at > utcnow(),
        )) or 0)
        if active_members + pending_invites >= int(user_limit):
            raise ApiError(429, "user_seat_limit_exceeded", "Workspace active user seat limit has been reached")
    token = secrets.token_urlsafe(32)
    row = Invitation(
        tenant_id=tenant.id, email=email.lower(), role=role, token_hash=hash_token(token),
        invited_by=actor.user.id, expires_at=utcnow() + timedelta(days=7),
    )
    db.add(row)
    audit(db, tenant_id=tenant.id, actor_type="user", actor_id=actor.user.id, action="member.invite",
          entity="invitation", entity_id=row.id, detail={"email": row.email, "role": role})
    await db.flush()
    return {**_invitation_out(row), "token": token}


@router.get("/settings/members")
async def list_members(principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(
        select(TenantMembership, User)
        .join(User, User.id == TenantMembership.user_id)
        .where(TenantMembership.tenant_id == principal.tenant_id)
        .order_by(User.email)
    )).all()
    invites = (await db.execute(
        select(Invitation).where(Invitation.tenant_id == principal.tenant_id, Invitation.accepted_at.is_(None), Invitation.revoked_at.is_(None))
    )).scalars().all()
    return {
        "items": [{**user_out(user, m.role), "membership_id": str(m.id), "active": m.active, "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None} for m, user in rows],
        "invitations": [_invitation_out(i) for i in invites],
    }


@router.post("/settings/invitations", status_code=201)
async def invite_member(body: InvitationCreateIn, principal: Principal = Depends(require(ROLE_ADMIN)), db: AsyncSession = Depends(get_db)):
    result = await _create_invitation(db, tenant=principal.tenant, email=str(body.email), role=body.role, actor=principal)
    await db.commit()
    return result


@router.delete("/settings/members/{membership_id}")
async def remove_member(membership_id: str, principal: Principal = Depends(require(ROLE_ADMIN)), db: AsyncSession = Depends(get_db)):
    try:
        mid = uuid.UUID(membership_id)
    except ValueError as exc:
        raise not_found("membership") from exc
    membership = (await db.execute(select(TenantMembership).where(
        TenantMembership.id == mid, TenantMembership.tenant_id == principal.tenant_id
    ))).scalar_one_or_none()
    if membership is None:
        raise not_found("membership")
    if membership.role == OWNER:
        owners = int((await db.execute(select(func.count()).select_from(TenantMembership).where(
            TenantMembership.tenant_id == principal.tenant_id, TenantMembership.role == OWNER, TenantMembership.active.is_(True)
        ))).scalar_one())
        if owners <= 1:
            raise conflict("last_owner", "A workspace must retain at least one active owner")
    membership.active = False
    audit(db, tenant_id=principal.tenant_id, actor_type="user", actor_id=principal.user.id, action="member.remove",
          entity="membership", entity_id=membership.id, detail={"user_id": str(membership.user_id)})
    await db.commit()
    return {"ok": True}


@router.post("/auth/invitations/accept")
async def accept_invitation(body: InvitationAcceptIn, db: AsyncSession = Depends(get_db)):
    from app.services.rate_limits import hit_shared

    allowed, retry = await hit_shared(db, f"invite:{hash_token(body.token)}", 8, 900)
    if not allowed:
        raise ApiError(429, "rate_limited", "Too many attempts. Try again later.", {"retry_after_s": round(retry)})
    invitation = (await db.execute(select(Invitation).where(Invitation.token_hash == hash_token(body.token)))).scalar_one_or_none()
    if invitation is None or invitation.revoked_at is not None or invitation.accepted_at is not None or invitation.expires_at <= utcnow():
        raise ApiError(410, "invitation_expired", "This invitation is invalid, expired, or already used")
    email = str(body.email).lower()
    if email != invitation.email.lower():
        raise ApiError(403, "invitation_email_mismatch", "Sign up with the email address this invitation was sent to")
    tenant = await db.get(Tenant, invitation.tenant_id)
    if tenant is None or tenant.status != "active":
        raise ApiError(403, "workspace_unavailable", "This workspace is unavailable")
    candidates = list((await db.execute(select(User).where(func.lower(User.email) == email, User.active.is_(True)))).scalars())
    matches = [user for user in candidates if verify_password(user.password_hash, body.password)]
    if candidates and not matches:
        raise conflict("account_exists", "An account already uses this email. Enter that account's password to accept the invitation.")
    if len(matches) > 1:
        existing_in_tenant = [u for u in matches if (await db.execute(select(TenantMembership.id).where(
            TenantMembership.user_id == u.id, TenantMembership.tenant_id == tenant.id
        ))).scalar_one_or_none() is not None]
        matches = existing_in_tenant or matches
    if len(matches) > 1:
        raise conflict("duplicate_identity", "This email has multiple existing accounts; ask the workspace owner to resolve the duplicate before accepting")
    user = matches[0] if matches else User(
        tenant_id=tenant.id, email=email, name=body.name or email.split("@")[0],
        password_hash=hash_password(body.password), role=invitation.role,
    )
    if not matches:
        db.add(user)
        await db.flush()
    membership = (await db.execute(select(TenantMembership).where(
        TenantMembership.user_id == user.id, TenantMembership.tenant_id == tenant.id
    ))).scalar_one_or_none()
    if membership is None:
        membership = TenantMembership(tenant_id=tenant.id, user_id=user.id, role=invitation.role, active=True)
        db.add(membership)
    else:
        membership.role = invitation.role
        membership.active = True
    invitation.accepted_at = utcnow()
    audit(db, tenant_id=tenant.id, actor_type="user", actor_id=user.id, action="member.accept_invitation",
          entity="membership", entity_id=membership.id, detail={"email": email})
    await db.commit()
    return {"ok": True, "tenant": tenant_out(tenant), "user": user_out(user, membership.role)}


# ---------------- onboarding ----------------
_ONBOARDING_STEPS = (
    ("workspace_profile", "Complete the workspace profile", False),
    ("brand", "Confirm brand and site settings", False),
    ("install_pack", "Install a workflow pack", False),
    ("first_workflow", "Add your first workflow", False),
    ("first_run", "Run a workflow", False),
    ("automation", "Schedule an automation", True),
    ("webhook", "Subscribe to webhook events", True),
    ("api_key", "Create an API key", True),
)


async def _onboarding_view(db: AsyncSession, tenant: Tenant) -> dict:
    stored = (tenant.settings or {}).get("onboarding") or {}
    overrides = stored.get("completed") or {}
    counts = {
        "install_pack": int(await db.scalar(select(func.count()).select_from(TenantPackInstallation).where(
            TenantPackInstallation.tenant_id == tenant.id, TenantPackInstallation.enabled.is_(True))) or 0),
        "first_workflow": int(await db.scalar(select(func.count()).select_from(TenantWorkflow).where(
            TenantWorkflow.tenant_id == tenant.id, TenantWorkflow.enabled.is_(True))) or 0),
        "first_run": int(await db.scalar(select(func.count()).select_from(WorkflowRun).where(
            WorkflowRun.tenant_id == tenant.id)) or 0),
        "automation": int(await db.scalar(select(func.count()).select_from(Automation).where(
            Automation.tenant_id == tenant.id)) or 0),
        "webhook": int(await db.scalar(select(func.count()).select_from(WebhookSubscription).where(
            WebhookSubscription.tenant_id == tenant.id, WebhookSubscription.enabled.is_(True))) or 0),
        "api_key": int(await db.scalar(select(func.count()).select_from(ApiKey).where(
            ApiKey.tenant_id == tenant.id, ApiKey.active.is_(True))) or 0),
    }
    settings = tenant.settings or {}
    brand = settings.get("brand") or {}
    derived = {
        "workspace_profile": bool(tenant.domain),
        "brand": bool(brand.get("name") and brand.get("site_url")),
        **{key: bool(counts.get(key)) for key in counts},
    }
    items = [{
        "key": key, "label": label, "optional": optional,
        "complete": bool(overrides.get(key, derived.get(key, False))),
    } for key, label, optional in _ONBOARDING_STEPS]
    required = [item for item in items if not item["optional"]]
    done = sum(1 for item in required if item["complete"])
    all_done = all(item["complete"] for item in required)
    return {
        "items": items,
        "completed_required": done,
        "required_total": len(required),
        "percent": round(100 * done / len(required)) if required else 100,
        "dismissed": bool(stored.get("dismissed")),
        "activated_at": stored.get("activated_at"),
        "activated": bool(stored.get("activated_at")) or all_done,
    }


@router.get("/settings/onboarding")
async def get_onboarding(principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    return await _onboarding_view(db, principal.tenant)


@router.put("/settings/onboarding")
async def update_onboarding(body: OnboardingIn, principal: Principal = Depends(require(ROLE_ADMIN)),
                            db: AsyncSession = Depends(get_db)):
    tenant = await db.get(Tenant, principal.tenant_id)
    stored = dict((tenant.settings or {}).get("onboarding") or {})
    known = {key for key, _, _ in _ONBOARDING_STEPS}
    if body.completed is not None:
        completed = dict(stored.get("completed") or {})
        for key, value in body.completed.items():
            if key not in known:
                raise bad_request("unknown_onboarding_step", f"Unknown onboarding step '{key}'")
            completed[key] = bool(value)
        stored["completed"] = completed
    if body.dismissed is not None:
        stored["dismissed"] = body.dismissed
    tenant.settings = {**(tenant.settings or {}), "onboarding": stored}
    audit(db, tenant_id=tenant.id, actor_type="user", actor_id=principal.user.id,
          action="onboarding.update", entity="tenant", entity_id=tenant.id,
          detail={"completed": body.completed, "dismissed": body.dismissed})
    await db.commit()
    return await _onboarding_view(db, tenant)


@router.post("/settings/onboarding/activate")
async def activate_onboarding(principal: Principal = Depends(require(ROLE_ADMIN)),
                              db: AsyncSession = Depends(get_db)):
    tenant = await db.get(Tenant, principal.tenant_id)
    view = await _onboarding_view(db, tenant)
    stored = dict((tenant.settings or {}).get("onboarding") or {})
    stored["activated_at"] = utcnow().isoformat()
    stored["dismissed"] = True
    tenant.settings = {**(tenant.settings or {}), "onboarding": stored}
    audit(db, tenant_id=tenant.id, actor_type="user", actor_id=principal.user.id,
          action="onboarding.activate", entity="tenant", entity_id=tenant.id,
          detail={"percent": view["percent"]})
    await db.commit()
    return await _onboarding_view(db, tenant)


@router.get("/platform/tenants")
async def platform_tenants(principal: Principal = Depends(require_platform_operator()), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(Tenant).order_by(Tenant.created_at))).scalars().all()
    return {"items": [tenant_out(t) | {"status": t.status} for t in rows]}


@router.post("/platform/tenants", status_code=201)
async def create_tenant(body: TenantCreateIn, principal: Principal = Depends(require_platform_operator()), db: AsyncSession = Depends(get_db)):
    try:
        ZoneInfo(body.timezone)
    except ZoneInfoNotFoundError as exc:
        raise bad_request("invalid_timezone", "Use a valid IANA timezone") from exc
    exists = (await db.execute(select(Tenant.id).where(Tenant.slug == body.slug))).scalar_one_or_none()
    if exists:
        raise conflict("tenant_exists", "A workspace with this slug already exists")
    tenant = Tenant(slug=body.slug, name=body.name, domain=body.domain, timezone=body.timezone, settings={}, status="active")
    db.add(tenant)
    await db.flush()
    audit(db, tenant_id=tenant.id, actor_type="user", actor_id=principal.user.id, action="tenant.create",
          entity="tenant", entity_id=tenant.id, detail={"slug": tenant.slug})
    await db.commit()
    return tenant_out(tenant) | {"status": tenant.status}


@router.post("/platform/tenants/{tenant_id}/invitations", status_code=201)
async def invite_tenant_owner(tenant_id: str, body: InvitationCreateIn, principal: Principal = Depends(require_platform_operator()), db: AsyncSession = Depends(get_db)):
    try:
        tid = uuid.UUID(tenant_id)
    except ValueError as exc:
        raise not_found("workspace") from exc
    tenant = await db.get(Tenant, tid)
    if tenant is None:
        raise not_found("workspace")
    result = await _create_invitation(db, tenant=tenant, email=str(body.email), role=OWNER, actor=principal)
    await db.commit()
    return result


@router.patch("/platform/tenants/{tenant_id}")
async def set_tenant_status(tenant_id: str, body: TenantStatusIn, principal: Principal = Depends(require_platform_operator()), db: AsyncSession = Depends(get_db)):
    try:
        tid = uuid.UUID(tenant_id)
    except ValueError as exc:
        raise not_found("workspace") from exc
    tenant = await db.get(Tenant, tid)
    if tenant is None:
        raise not_found("workspace")
    tenant.status = body.status
    audit(db, tenant_id=tenant.id, actor_type="user", actor_id=principal.user.id, action="tenant.status",
          entity="tenant", entity_id=tenant.id, detail={"status": tenant.status})
    await db.commit()
    return tenant_out(tenant) | {"status": tenant.status}
