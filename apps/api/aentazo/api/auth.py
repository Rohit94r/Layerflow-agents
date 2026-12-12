from __future__ import annotations

import re
import secrets
from datetime import timedelta
from urllib.parse import urlencode

import httpx

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from aentazo.core.audit import audit
from aentazo.core.config import get_settings
from aentazo.core.db import utcnow
from aentazo.core.deps import Principal, client_ip, current_principal, get_db
from aentazo.core.errors import ApiError
from aentazo.core.permissions import permissions_for
from aentazo.core.ratelimit import limiter
from aentazo.core.security import (
    CSRF_COOKIE,
    SESSION_COOKIE,
    hash_password,
    hash_token,
    new_token,
    verify_password,
)
from aentazo.models import Membership, Session, Tenant, User
from aentazo.api.accounts import LoginIn, RegisterIn, SetupIn, tenant_out, user_out
from aentazo.services.slug import slugify

router = APIRouter(prefix="/auth", tags=["auth"])


def _set_cookies(response: Response, token: str, csrf: str) -> None:
    s = get_settings()
    max_age = s.session_days * 86400
    response.set_cookie(SESSION_COOKIE, token, max_age=max_age, httponly=True, samesite="lax", secure=s.secure_cookies, path="/")
    response.set_cookie(CSRF_COOKIE, csrf, max_age=max_age, httponly=False, samesite="lax", secure=s.secure_cookies, path="/")


def _open_session(db: AsyncSession, user: User, request: Request) -> tuple[str, str]:
    """Create a session row and stamp the login time. Caller commits."""
    s = get_settings()
    token, csrf = new_token(), new_token()
    db.add(
        Session(
            user_id=user.id,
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
    return {"needs_setup": await _user_count(db) == 0, "google_enabled": get_settings().google_enabled}


@router.post("/setup")
async def setup(body: SetupIn, request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    """Create the first owner account. Refuses once any user exists (no open sign-up)."""
    s = get_settings()
    ip = client_ip(request)
    allowed, retry = limiter.hit(f"setup:{ip}", 5, 900)
    if not allowed:
        raise ApiError(429, "rate_limited", "Too many attempts. Try again later.", {"retry_after_s": round(retry)})
    if await _user_count(db) > 0:
        raise ApiError(409, "setup_complete", "This instance already has an account. Sign in instead.")

    tenant = (
        await db.execute(select(Tenant).where(Tenant.slug == s.tenant_default).limit(1))
    ).scalar_one_or_none()
    if tenant is None:
        tenant = (await db.execute(select(Tenant).order_by(Tenant.created_at).limit(1))).scalar_one_or_none()
    if tenant is None:
        raise ApiError(400, "no_tenant", "No tenant exists yet. Run `python -m aentazo.cli bootstrap` first.")

    user = User(
        tenant_id=tenant.id,
        email=str(body.email),
        name=body.name or "Owner",
        password_hash=hash_password(body.password),
        role="owner",
        is_platform_admin=True,  # the first account on an instance operates the platform
    )
    db.add(user)
    await db.flush()
    db.add(Membership(user_id=user.id, tenant_id=tenant.id, role="owner", status="active"))
    user.tenant = tenant
    token, csrf = _open_session(db, user, request)
    audit(db, tenant_id=tenant.id, actor_type="user", actor_id=user.id, action="auth.setup", entity="user", entity_id=user.id, detail={"ip": ip})
    await db.commit()
    limiter.reset(f"setup:{ip}")
    _set_cookies(response, token, csrf)
    return {"user": user_out(user), "tenant": tenant_out(tenant), "csrf_token": csrf}


@router.get("/session")
async def session_status(request: Request, db: AsyncSession = Depends(get_db)):
    """Public auth probe for the dashboard: returns 200 with authenticated=false instead of a 401."""
    if get_settings().disable_auth:
        return {"authenticated": True}
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return {"authenticated": False}
    active = (
        await db.execute(
            select(Session.id)
            .join(User, User.id == Session.user_id)
            .where(Session.token_hash == hash_token(token), Session.expires_at > utcnow(), User.active.is_(True))
            .limit(1)
        )
    ).scalar_one_or_none()
    return {"authenticated": active is not None}


@router.post("/login")
async def login(body: LoginIn, request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    s = get_settings()
    ip = client_ip(request)
    allowed, retry = limiter.hit(f"login:{ip}", s.login_attempts_per_15min, 900)
    if not allowed:
        raise ApiError(429, "rate_limited", "Too many sign-in attempts. Try again later.", {"retry_after_s": round(retry)})
    user = (
        await db.execute(select(User).where(func.lower(User.email) == body.email.lower(), User.active.is_(True)).limit(1))
    ).scalar_one_or_none()
    if user is None or not verify_password(user.password_hash, body.password):
        raise ApiError(401, "invalid_credentials", "Email or password is incorrect")
    from aentazo.core.deps import promote_configured_admin

    await promote_configured_admin(db, user)
    token, csrf = _open_session(db, user, request)
    # An invited member becomes active on first sign-in.
    for m in (await db.execute(select(Membership).where(Membership.user_id == user.id, Membership.status == "invited"))).scalars():
        m.status = "active"
    audit(db, tenant_id=user.tenant_id, actor_type="user", actor_id=user.id, action="auth.login", entity="user", entity_id=user.id, detail={"ip": ip})
    await db.commit()
    limiter.reset(f"login:{ip}")
    _set_cookies(response, token, csrf)
    return {"user": user_out(user), "tenant": tenant_out(user.tenant), "csrf_token": csrf}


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


async def me_payload(db: AsyncSession, principal: Principal, csrf: str | None) -> dict:
    """/auth/me: the user, the active workspace with the user's role + permissions there, and every workspace the
    user can open (memberships; platform admins also see all others, flagged `member: false`)."""
    from aentazo.core.permissions import public_permissions
    from aentazo.platform.serializers import workspace_lite_out

    rows = (await db.execute(
        select(Membership, Tenant).join(Tenant, Tenant.id == Membership.tenant_id)
        .where(Membership.user_id == principal.user.id, Membership.status == "active").order_by(Tenant.created_at)
    )).all()
    roles = {t.id: (m.role, t) for m, t in rows}
    home = principal.home_tenant or principal.user.tenant
    if home.id not in roles:  # pre-membership users keep their own workspace
        from aentazo.core.permissions import LEGACY_ROLE

        roles[home.id] = (LEGACY_ROLE.get(principal.user.role, "viewer"), home)
    items = [{**workspace_lite_out(t), "role": role, "member": True} for role, t in roles.values()]
    if principal.is_platform_admin:
        others = (await db.execute(select(Tenant).where(Tenant.id.not_in(list(roles))).order_by(Tenant.created_at))).scalars()
        items += [{**workspace_lite_out(t), "role": None, "member": False} for t in others]
    return {
        "user": user_out(principal.user),
        "tenant": tenant_out(principal.tenant),
        "workspaces": items,
        "role": principal.role,
        "permissions": public_permissions(principal.permissions),
        "support_access": principal.support_access,
        "signup_enabled": get_settings().allow_signup,
        "csrf_token": csrf,
        "provider": get_settings().model_provider,
    }


@router.post("/register")
async def register(body: RegisterIn, request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    """Self-service sign-up (ALLOW_SIGNUP=true): a user, their company workspace on the free plan and an owner
    membership, then a session."""
    import re

    s = get_settings()
    if not s.allow_signup:
        raise ApiError(403, "signup_disabled", "Sign-up is not enabled on this server. Ask the operator for an invite.")
    ip = client_ip(request)
    allowed, retry = limiter.hit(f"register:{ip}", 5, 3600)
    if not allowed:
        raise ApiError(429, "rate_limited", "Too many sign-ups from this address. Try again later.", {"retry_after_s": round(retry)})
    if (await db.execute(select(User.id).where(func.lower(User.email) == body.email.lower()).limit(1))).scalar_one_or_none():
        raise ApiError(409, "email_taken", "An account with this email already exists. Sign in instead.")
    base = re.sub(r"-+", "-", slugify(body.company, max_words=4)).strip("-")[:36] or "workspace"
    slug, n = base, 2
    while (await db.execute(select(Tenant.id).where(Tenant.slug == slug))).scalar_one_or_none() is not None:
        slug, n = f"{base}-{n}", n + 1
    website = (body.website or "").strip() or None
    domain = website.removeprefix("https://").removeprefix("http://").split("/")[0] if website else None
    tenant = Tenant(slug=slug, name=body.company, domain=domain, website=website, timezone="Asia/Kolkata",
                    industry=body.industry or "other", modules=["pipelines", "datasets", "assistant"], plan="free",
                    settings={"brand": {"name": body.company, "short_name": body.company[:24], **({"site_url": website} if website else {})}})
    db.add(tenant)
    await db.flush()
    user = User(tenant_id=tenant.id, email=str(body.email).lower(), name=body.name, role="owner",
                password_hash=hash_password(body.password))
    db.add(user)
    await db.flush()
    db.add(Membership(user_id=user.id, tenant_id=tenant.id, role="owner", status="active"))
    if body.teams:
        from aentazo.harness.install import activate_team
        from aentazo.harness.registry import get_registry

        for team in dict.fromkeys(t for t in body.teams if t in get_registry().teams):
            await activate_team(db, tenant, team, user_id=user.id)
    user.tenant = tenant
    token, csrf = _open_session(db, user, request)
    audit(db, tenant_id=tenant.id, actor_type="user", actor_id=user.id, action="workspace.registered", entity="tenant",
          entity_id=tenant.id, detail={"message": f"{body.company} signed up", "ip": ip})
    await db.commit()
    _set_cookies(response, token, csrf)
    principal = Principal(user=user, tenant=tenant, session_id="new", home_tenant=tenant, workspace_role="owner",
                          permissions=permissions_for("owner"))
    return await me_payload(db, principal, csrf)


@router.get("/me")
async def me(request: Request, principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    return await me_payload(db, principal, request.cookies.get(CSRF_COOKIE))


# ---------------- Sign in with Google ----------------
GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
OAUTH_STATE_COOKIE = "lf_oauth_state"


def _safe_next(value: str | None) -> str:
    return value if value and value.startswith("/") and not value.startswith("//") else "/"


def _login_error(code: str) -> RedirectResponse:
    resp = RedirectResponse(f"/login?{urlencode({'error': code})}", status_code=303)
    resp.delete_cookie(OAUTH_STATE_COOKIE, path="/")
    return resp


@router.get("/google/start")
async def google_start(next: str | None = None):
    """Send the browser to Google's consent screen. A random `state` (cookie + query) defends against CSRF."""
    s = get_settings()
    if not s.google_enabled:
        return _login_error("google_disabled")
    state = secrets.token_urlsafe(24)
    params = {
        "client_id": s.google_client_id.strip(),
        "redirect_uri": s.google_redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "prompt": "select_account",
    }
    resp = RedirectResponse(f"{GOOGLE_AUTH_URL}?{urlencode(params)}", status_code=303)
    resp.set_cookie(OAUTH_STATE_COOKIE, f"{state}|{_safe_next(next)}", max_age=600, httponly=True, samesite="lax",
                    secure=s.secure_cookies, path="/")
    return resp


@router.get("/google/callback")
async def google_callback(request: Request, code: str | None = None, state: str | None = None, error: str | None = None,
                          db: AsyncSession = Depends(get_db)):
    """Google redirects here. Exchange the code, require a verified email, then sign in (or create the account)."""
    s = get_settings()
    if not s.google_enabled:
        return _login_error("google_disabled")
    if error or not code or not state:
        return _login_error("google_cancelled")
    cookie = request.cookies.get(OAUTH_STATE_COOKIE) or ""
    expected, _, nxt = cookie.partition("|")
    if not expected or not secrets.compare_digest(expected, state):
        return _login_error("google_state")
    ip = client_ip(request)
    allowed, _retry = limiter.hit(f"google:{ip}", 20, 900)
    if not allowed:
        return _login_error("rate_limited")

    try:
        async with httpx.AsyncClient(timeout=15) as http:
            tok = await http.post(GOOGLE_TOKEN_URL, data={
                "code": code, "client_id": s.google_client_id.strip(), "client_secret": s.google_client_secret.strip(),
                "redirect_uri": s.google_redirect_uri, "grant_type": "authorization_code",
            })
            if tok.status_code != 200:
                return _login_error("google_exchange")
            info = await http.get(GOOGLE_USERINFO_URL, headers={"Authorization": f"Bearer {tok.json().get('access_token', '')}"})
            if info.status_code != 200:
                return _login_error("google_exchange")
            profile = info.json()
    except (httpx.HTTPError, ValueError):
        return _login_error("google_unreachable")

    email = str(profile.get("email") or "").strip().lower()
    if not email or profile.get("email_verified") is not True:
        return _login_error("google_unverified")
    name = (profile.get("name") or "").strip() or None

    user = (await db.execute(select(User).where(func.lower(User.email) == email).limit(1))).scalar_one_or_none()
    first_user = await _user_count(db) == 0
    if user is not None and not user.active:
        return _login_error("account_disabled")
    if user is None:
        if first_user:
            tenant = (await db.execute(select(Tenant).where(Tenant.slug == s.tenant_default).limit(1))).scalar_one_or_none() \
                or (await db.execute(select(Tenant).order_by(Tenant.created_at).limit(1))).scalar_one_or_none()
            if tenant is None:
                return _login_error("no_tenant")
            role, platform_admin = "owner", True  # the first account on an instance operates the platform
        elif s.allow_signup:
            company = name or email.split("@")[0]
            base = re.sub(r"-+", "-", slugify(company, max_words=4)).strip("-")[:36] or "workspace"
            slug, n = base, 2
            while (await db.execute(select(Tenant.id).where(Tenant.slug == slug))).scalar_one_or_none() is not None:
                slug, n = f"{base}-{n}", n + 1
            tenant = Tenant(slug=slug, name=company, timezone="Asia/Kolkata", industry="other",
                            modules=["pipelines", "datasets", "assistant"], plan="free",
                            settings={"brand": {"name": company, "short_name": company[:24]}})
            db.add(tenant)
            await db.flush()
            role, platform_admin = "owner", False
        else:
            return _login_error("no_account")
        # Google-only accounts get an unguessable password so password sign-in stays closed until one is set.
        user = User(tenant_id=tenant.id, email=email, name=name, role=role, is_platform_admin=platform_admin,
                    password_hash=hash_password(secrets.token_urlsafe(32)))
        db.add(user)
        await db.flush()
        db.add(Membership(user_id=user.id, tenant_id=tenant.id, role="owner", status="active"))
        user.tenant = tenant
        audit(db, tenant_id=tenant.id, actor_type="user", actor_id=user.id, action="auth.google_signup", entity="user",
              entity_id=user.id, detail={"ip": ip})
    elif not user.name and name:
        user.name = name
    for m in (await db.execute(select(Membership).where(Membership.user_id == user.id, Membership.status == "invited"))).scalars():
        m.status = "active"
    token, csrf = _open_session(db, user, request)
    audit(db, tenant_id=user.tenant_id, actor_type="user", actor_id=user.id, action="auth.login", entity="user",
          entity_id=user.id, detail={"ip": ip, "via": "google"})
    await db.commit()
    resp = RedirectResponse(_safe_next(nxt), status_code=303)
    resp.delete_cookie(OAUTH_STATE_COOKIE, path="/")
    _set_cookies(resp, token, csrf)
    return resp
