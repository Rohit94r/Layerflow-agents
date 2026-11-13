"""Request dependencies: DB session, authenticated user, CSRF and per-session rate limits, role guards."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
import ipaddress
import re
import uuid

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import session_factory, utcnow
from app.core.errors import ApiError, forbidden
from app.core.security import CSRF_COOKIE, CSRF_HEADER, SESSION_COOKIE, constant_time_equals, hash_token
from app.models import ApiKey, Session, Tenant, TenantMembership, User

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

ROLE_ADMIN = frozenset({"owner", "admin"})
ROLE_CONTENT = frozenset({"owner", "admin", "editor"})
ROLE_REVIEW = frozenset({"owner", "admin", "editor", "reviewer"})
ROLE_PUBLISH = frozenset({"owner", "admin", "editor", "reviewer"})


async def get_db() -> AsyncIterator[AsyncSession]:
    async with session_factory()() as session:
        yield session


@dataclass
class Principal:
    user: User
    tenant: Tenant
    membership: TenantMembership
    session_id: str
    api_key_id: uuid.UUID | None = None
    api_key_scopes: frozenset[str] = frozenset()

    @property
    def tenant_id(self):
        return self.tenant.id

    @property
    def role(self) -> str:
        return self.membership.role

    def can(self, roles: frozenset[str]) -> bool:
        return self.membership.role in roles


def client_ip(request: Request) -> str:
    peer = request.client.host if request.client else "unknown"
    try:
        peer_ip = ipaddress.ip_address(peer)
    except ValueError:
        return peer
    networks = []
    for value in get_settings().trusted_proxy_cidrs.split(","):
        try:
            if value.strip():
                networks.append(ipaddress.ip_network(value.strip(), strict=False))
        except ValueError:
            continue
    is_trusted = lambda ip: any(ip in network for network in networks)
    if not is_trusted(peer_ip):
        return str(peer_ip)
    for raw in reversed(request.headers.get("x-forwarded-for", "").split(",")):
        try:
            candidate = ipaddress.ip_address(raw.strip())
        except ValueError:
            return str(peer_ip)
        if not is_trusted(candidate):
            return str(candidate)
    return str(peer_ip)


def _api_key_scope(request: Request) -> str | None:
    if request.url.path == "/api/v1/mcp":
        return "api.read"
    if request.method in SAFE_METHODS:
        if request.url.path in {"/api/v1/settings/webhooks", "/api/v1/settings/webhooks/deliveries"}:
            return "api.read"
        if re.fullmatch(r"/api/v1/(workflow-packs|workflows|runs|agents|tools)(/[^/]*)?", request.url.path):
            return "api.read"
        return None
    path = request.url.path
    if request.method == "POST" and re.fullmatch(r"/api/v1/workflows/[^/]+/runs", path):
        return "workflow.run"
    if request.method == "POST" and re.fullmatch(r"/api/v1/runs/[^/]+/approvals/[^/]+", path):
        return "workflow.approve"
    return None


async def current_principal(request: Request, db: AsyncSession = Depends(get_db)) -> Principal:
    settings = get_settings()

    # Local development escape hatch. Auth is bypassed completely: every request is the
    # first active user (normally the owner). Never enable this on a shared/public host.
    if settings.disable_auth:
        user = (
            await db.execute(select(User).where(User.active.is_(True)).order_by(User.created_at).limit(1))
        ).scalar_one_or_none()
        if user is None:
            raise ApiError(503, "no_local_user", "DISABLE_AUTH is on but no active user exists. Run: python -m app.cli bootstrap")
        membership = (await db.execute(select(TenantMembership).where(
            TenantMembership.user_id == user.id, TenantMembership.tenant_id == user.tenant_id, TenantMembership.active.is_(True)
        ))).scalar_one_or_none()
        if membership is None:
            raise ApiError(503, "no_local_membership", "No active workspace membership exists")
        return Principal(user=user, tenant=user.tenant, membership=membership, session_id="local-dev")

    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        authorization = request.headers.get("authorization", "")
        if not authorization.startswith("Bearer "):
            raise ApiError(401, "unauthenticated", "Sign in to continue")
        raw_key = authorization.removeprefix("Bearer ").strip()
        key_row = (await db.execute(select(ApiKey, User).join(User, User.id == ApiKey.user_id).where(
            ApiKey.token_hash == hash_token(raw_key), ApiKey.active.is_(True), User.active.is_(True),
        ))).first()
        if key_row is None:
            raise ApiError(401, "invalid_api_key", "API key is invalid or revoked")
        api_key, user = key_row
        if api_key.expires_at is not None and api_key.expires_at <= utcnow():
            raise ApiError(401, "api_key_expired", "API key has expired")
        required_scope = _api_key_scope(request)
        if required_scope is None or required_scope not in api_key.scopes:
            raise ApiError(403, "api_key_scope_denied", "API key is not authorized for this operation")
        membership = (await db.execute(select(TenantMembership).where(
            TenantMembership.user_id == user.id, TenantMembership.tenant_id == api_key.tenant_id,
            TenantMembership.active.is_(True),
        ))).scalar_one_or_none()
        tenant = await db.get(Tenant, api_key.tenant_id)
        if membership is None or tenant is None or tenant.status != "active":
            raise ApiError(403, "workspace_access_revoked", "API key workspace access is no longer active")
        api_key.last_used_at = utcnow()
        from app.services.rate_limits import hit_shared

        allowed, retry = await hit_shared(db, f"api-key:{api_key.id}", settings.rate_limit_mutations_per_min, 60)
        if not allowed:
            raise ApiError(429, "rate_limited", "API key rate limit exceeded", {"retry_after_s": round(retry, 1)})
        return Principal(user=user, tenant=tenant, membership=membership, session_id=f"api-key:{api_key.id}",
                         api_key_id=api_key.id, api_key_scopes=frozenset(api_key.scopes))
    row = (
        await db.execute(
            select(Session, User)
            .join(User, User.id == Session.user_id)
            .where(Session.token_hash == hash_token(token))
        )
    ).first()
    if row is None:
        raise ApiError(401, "unauthenticated", "Session expired or invalid")
    sess, user = row
    if sess.expires_at < utcnow() or not user.active:
        raise ApiError(401, "unauthenticated", "Session expired")

    if request.method not in SAFE_METHODS:
        header = request.headers.get(CSRF_HEADER, "")
        cookie = request.cookies.get(CSRF_COOKIE, "")
        if not header or not cookie or not constant_time_equals(header, cookie):
            raise ApiError(403, "csrf_failed", "Missing or invalid CSRF token. Reload the page and try again.")
        from app.services.rate_limits import hit_shared

        allowed, retry = await hit_shared(db, f"mut:{sess.id}", settings.rate_limit_mutations_per_min, 60)
    else:
        from app.services.rate_limits import hit_shared

        allowed, retry = await hit_shared(db, f"read:{sess.id}", settings.rate_limit_reads_per_min, 60)
    if not allowed:
        raise ApiError(429, "rate_limited", "Too many requests, slow down.", {"retry_after_s": round(retry, 1)})

    tenant_id = sess.active_tenant_id or user.tenant_id
    membership = (
        await db.execute(
            select(TenantMembership).where(
                TenantMembership.user_id == user.id,
                TenantMembership.tenant_id == tenant_id,
                TenantMembership.active.is_(True),
            )
        )
    ).scalar_one_or_none()
    if membership is None:
        raise ApiError(403, "workspace_access_revoked", "This account no longer has access to the active workspace")
    tenant = (await db.execute(select(Tenant).where(Tenant.id == tenant_id))).scalar_one_or_none()
    if tenant is None or tenant.status != "active":
        raise ApiError(403, "workspace_suspended", "This workspace is currently unavailable")
    return Principal(user=user, tenant=tenant, membership=membership, session_id=str(sess.id))


def require(roles: frozenset[str]) -> Callable:
    async def _dep(principal: Principal = Depends(current_principal)) -> Principal:
        if not principal.can(roles):
            raise forbidden(f"Your role ({principal.role}) cannot perform this action")
        if principal.api_key_id is not None:
            scope = "workspace.admin" if roles == ROLE_ADMIN else "content.write" if roles == ROLE_CONTENT else "content.review" if roles == ROLE_REVIEW else "content.publish"
            if scope not in principal.api_key_scopes:
                raise forbidden(f"API key is missing scope '{scope}'")
        return principal

    return _dep


def require_scope(scope: str, roles: frozenset[str]) -> Callable:
    async def _dep(principal: Principal = Depends(current_principal)) -> Principal:
        if not principal.can(roles):
            raise forbidden(f"Your role ({principal.role}) cannot perform this action")
        if principal.api_key_id is not None and scope not in principal.api_key_scopes:
            raise forbidden(f"API key is missing scope '{scope}'")
        return principal

    return _dep


def require_platform_operator() -> Callable:
    async def _dep(principal: Principal = Depends(current_principal)) -> Principal:
        if principal.user.platform_role != "operator":
            raise forbidden("Platform operator access is required")
        return principal

    return _dep
