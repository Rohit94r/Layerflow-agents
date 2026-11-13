from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import audit
from app.core.config import get_settings
from app.core.db import utcnow
from app.core.deps import Principal, client_ip, current_principal, get_db
from app.core.errors import ApiError
from app.core.security import CSRF_COOKIE, SESSION_COOKIE, hash_password, hash_token, new_token, verify_password
from app.models import PlatformInstallation, Session, Tenant, TenantMembership, User
from app.schemas import LoginIn, SetupIn, WorkspaceSwitchIn
from app.serializers import tenant_out, user_out

router = APIRouter(prefix="/auth", tags=["auth"])


def _set_cookies(response: Response, token: str, csrf: str) -> None:
    s = get_settings()
    max_age = s.session_days * 86400
    response.set_cookie(SESSION_COOKIE, token, max_age=max_age, httponly=True, samesite="lax", secure=s.secure_cookies, path="/")
    response.set_cookie(CSRF_COOKIE, csrf, max_age=max_age, httponly=False, samesite="lax", secure=s.secure_cookies, path="/")


def _open_session(db: AsyncSession, user: User, tenant_id, request: Request) -> tuple[str, str]:
    """Create a session row and stamp the login time. Caller commits."""
    s = get_settings()
    token, csrf = new_token(), new_token()
    db.add(
        Session(
            user_id=user.id,
            active_tenant_id=tenant_id,
            token_hash=hash_token(token),
            expires_at=utcnow() + timedelta(days=s.session_days),
            ip=client_ip(request),
            user_agent=(request.headers.get("user-agent") or "")[:400],
        )
    )
    user.last_login_at = utcnow()
    return token, csrf


async def _user_count(db: AsyncSession) -> int:
    return int((await db.execute(select(func.count()).select_from(User))).scalar_one())


@router.get("/setup")
async def setup_status(db: AsyncSession = Depends(get_db)):
    """Whether the first-run "create admin account" screen should be shown."""
    return {"needs_setup": await _user_count(db) == 0}


@router.post("/setup")
async def setup(body: SetupIn, request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    """Create the first owner account. Refuses once any user exists (no open sign-up)."""
    s = get_settings()
    ip = client_ip(request)
    from app.services.rate_limits import hit_shared

    allowed, retry = await hit_shared(db, f"setup:{ip}", 5, 900)
    if not allowed:
        raise ApiError(429, "rate_limited", "Too many attempts. Try again later.", {"retry_after_s": round(retry)})
    if await _user_count(db) > 0:
        raise ApiError(409, "setup_complete", "This instance already has an account. Sign in instead.")

    await db.execute(text(
        "INSERT INTO platform_installation (id, setup_complete) VALUES (1, false) ON CONFLICT (id) DO NOTHING"
    ))
    claim = await db.execute(
        update(PlatformInstallation).where(
            PlatformInstallation.id == 1, PlatformInstallation.setup_complete.is_(False)
        ).values(setup_complete=True)
    )
    if claim.rowcount != 1:
        await db.rollback()
        raise ApiError(409, "setup_complete", "This instance already has an account. Sign in instead.")

    tenant = (
        await db.execute(select(Tenant).where(Tenant.slug == s.tenant_default).limit(1))
    ).scalar_one_or_none()
    if tenant is None:
        tenant = (await db.execute(select(Tenant).order_by(Tenant.created_at).limit(1))).scalar_one_or_none()
    if tenant is None:
        tenant = Tenant(slug=s.tenant_default, name=s.tenant_default.upper(), timezone="UTC", settings={})
        db.add(tenant)
        await db.flush()

    user = User(
        tenant_id=tenant.id,
        email=str(body.email),
        name=body.name or "Owner",
        password_hash=hash_password(body.password),
        role="owner",
        platform_role="operator",
    )
    db.add(user)
    await db.flush()
    membership = TenantMembership(tenant_id=tenant.id, user_id=user.id, role="owner", active=True)
    db.add(membership)
    user.tenant = tenant
    token, csrf = _open_session(db, user, tenant.id, request)
    audit(db, tenant_id=tenant.id, actor_type="user", actor_id=user.id, action="auth.setup", entity="user", entity_id=user.id, detail={"ip": ip})
    await db.commit()
    _set_cookies(response, token, csrf)
    return {"user": user_out(user, membership.role), "tenant": tenant_out(tenant), "csrf_token": csrf}


@router.post("/login")
async def login(body: LoginIn, request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    s = get_settings()
    ip = client_ip(request)
    from app.services.rate_limits import hit_shared

    allowed, retry = await hit_shared(db, f"login:{ip}", s.login_attempts_per_15min, 900)
    if not allowed:
        raise ApiError(429, "rate_limited", "Too many sign-in attempts. Try again later.", {"retry_after_s": round(retry)})
    query = select(User).where(func.lower(User.email) == body.email.lower(), User.active.is_(True))
    if body.tenant_slug:
        query = query.join(Tenant, Tenant.id == User.tenant_id).where(Tenant.slug == body.tenant_slug)
    candidates = list((await db.execute(query.order_by(User.created_at).limit(20))).scalars())
    matches = [u for u in candidates if verify_password(u.password_hash, body.password)]
    if not matches:
        raise ApiError(401, "invalid_credentials", "Email or password is incorrect")
    if len(matches) > 1:
        workspaces = []
        for candidate in matches:
            memberships = (await db.execute(
                select(Tenant, TenantMembership)
                .join(TenantMembership, TenantMembership.tenant_id == Tenant.id)
                .where(TenantMembership.user_id == candidate.id, TenantMembership.active.is_(True), Tenant.status == "active")
            )).all()
            workspaces.extend({"slug": t.slug, "name": t.name} for t, _ in memberships)
        raise ApiError(409, "workspace_required", "Choose a workspace to finish signing in", {"workspaces": workspaces})
    user = matches[0]
    memberships = list((await db.execute(
        select(Tenant, TenantMembership)
        .join(TenantMembership, TenantMembership.tenant_id == Tenant.id)
        .where(TenantMembership.user_id == user.id, TenantMembership.active.is_(True), Tenant.status == "active")
        .order_by(Tenant.id != user.tenant_id, Tenant.name)
    )).all())
    if not memberships:
        raise ApiError(403, "no_workspace", "This account has no active workspace")
    tenant, membership = memberships[0]
    token, csrf = _open_session(db, user, tenant.id, request)
    audit(db, tenant_id=tenant.id, actor_type="user", actor_id=user.id, action="auth.login", entity="user", entity_id=user.id, detail={"ip": ip})
    await db.commit()
    _set_cookies(response, token, csrf)
    return {"user": user_out(user, membership.role), "tenant": tenant_out(tenant), "csrf_token": csrf}


@router.post("/logout")
async def logout(request: Request, response: Response, principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        await db.execute(delete(Session).where(Session.token_hash == hash_token(token)))
        audit(db, tenant_id=principal.tenant_id, actor_type="user", actor_id=principal.user.id, action="auth.logout", entity="user", entity_id=principal.user.id)
        await db.commit()
    response.delete_cookie(SESSION_COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")
    return {"ok": True}


@router.get("/me")
async def me(request: Request, principal: Principal = Depends(current_principal)):
    return {
        "user": user_out(principal.user, principal.role),
        "tenant": tenant_out(principal.tenant),
        "csrf_token": request.cookies.get(CSRF_COOKIE),
        "provider": get_settings().model_provider,
        "platform_role": principal.user.platform_role,
    }


@router.get("/workspaces")
async def workspaces(principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(
        select(Tenant, TenantMembership)
        .join(TenantMembership, TenantMembership.tenant_id == Tenant.id)
        .where(TenantMembership.user_id == principal.user.id, TenantMembership.active.is_(True), Tenant.status == "active")
        .order_by(Tenant.name)
    )).all()
    return {"items": [{**tenant_out(tenant), "role": membership.role, "active": tenant.id == principal.tenant_id} for tenant, membership in rows]}


@router.post("/workspaces/switch")
async def switch_workspace(
    body: WorkspaceSwitchIn,
    request: Request,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_db),
):
    from app.routers.common import parse_id

    tenant_id = parse_id(body.tenant_id, "workspace")
    row = (await db.execute(
        select(Tenant, TenantMembership)
        .join(TenantMembership, TenantMembership.tenant_id == Tenant.id)
        .where(Tenant.id == tenant_id, TenantMembership.user_id == principal.user.id,
               TenantMembership.active.is_(True), Tenant.status == "active")
    )).first()
    if row is None:
        raise ApiError(404, "workspace_not_found", "Workspace not found")
    tenant, membership = row
    if principal.session_id != "local-dev":
        session = await db.get(Session, parse_id(principal.session_id, "session"))
        if session is None:
            raise ApiError(401, "unauthenticated", "Session expired or invalid")
        session.active_tenant_id = tenant.id
    audit(db, tenant_id=tenant.id, actor_type="user", actor_id=principal.user.id, action="workspace.switch", entity="tenant", entity_id=tenant.id)
    await db.commit()
    return {"user": user_out(principal.user, membership.role), "tenant": tenant_out(tenant)}
