"""Auth, CSRF, roles, rate limits and the public health check."""

from __future__ import annotations

from sqlalchemy import delete

from app.core.db import session_factory
from app.models import User
from tests.conftest import ADMIN_EMAIL, ADMIN_PASSWORD, login

API = "/api/v1"


# ---------------- auth ----------------
async def test_login_me_logout(client):
    r = await client.post(f"{API}/auth/login", json={"email": "owner@main.example", "password": "wrong-password"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "invalid_credentials"
    await login(client)
    me = (await client.get(f"{API}/auth/me")).json()
    assert me["user"]["role"] == "owner" and me["tenant"]["slug"] == "main" and me["provider"] == "mock"
    assert (await client.post(f"{API}/auth/logout")).status_code == 200
    assert (await client.get(f"{API}/auth/me")).status_code == 401


async def test_login_rate_limit(client):
    for _ in range(5):
        await client.post(f"{API}/auth/login", json={"email": "owner@main.example", "password": "nope-nope-nope"})
    r = await client.post(f"{API}/auth/login", json={"email": "owner@main.example", "password": ADMIN_PASSWORD})
    assert r.status_code == 429


async def test_first_run_setup_creates_only_owner(client, tenant):
    async with session_factory()() as db:
        await db.execute(delete(User))
        await db.commit()
    assert (await client.get(f"{API}/auth/setup")).json()["needs_setup"] is True
    r = await client.post(
        f"{API}/auth/setup",
        json={"name": "Founder", "email": "founder@main.example", "password": "a-long-password"},
    )
    assert r.status_code == 200 and r.json()["user"]["role"] == "owner"
    assert (await client.get(f"{API}/auth/me")).json()["user"]["email"] == "founder@main.example"
    # No open sign-up: once an account exists, setup is closed
    again = await client.post(f"{API}/auth/setup", json={"email": "x@main.example", "password": "a-long-password"})
    assert again.status_code == 409 and again.json()["error"]["code"] == "setup_complete"
    assert (await client.get(f"{API}/auth/setup")).json()["needs_setup"] is False


async def test_setup_rejects_short_password(client, tenant):
    async with session_factory()() as db:
        await db.execute(delete(User))
        await db.commit()
    r = await client.post(f"{API}/auth/setup", json={"email": "x@main.example", "password": "short"})
    assert r.status_code == 422


async def test_csrf_required_on_mutations(authed):
    token = authed.headers.pop("X-CSRF-Token")
    r = await authed.post(f"{API}/notifications/read-all", json={})
    assert r.status_code == 403 and r.json()["error"]["code"] == "csrf_failed"
    authed.headers["X-CSRF-Token"] = token
    assert (await authed.post(f"{API}/notifications/read-all", json={})).status_code == 200


async def test_reviewer_cannot_change_workspace(client):
    await login(client, "reviewer@main.example")
    r = await client.patch(f"{API}/workspaces/main", json={"name": "Hacked"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "permission_denied"


async def test_health_public(client):
    body = (await client.get(f"{API}/health")).json()
    assert body["checks"]["database"]["status"] == "ok"
    assert body["checks"]["model"]["provider"] == "mock"
    assert body["checks"]["worker"]["status"] == "down"  # no worker heartbeat yet — reported, not hidden


# ---------------- discovery ----------------


# ---------------- Sign in with Google ----------------
def _google_on(monkeypatch, allow_signup: bool = False):
    from app.core.config import reset_settings_cache

    monkeypatch.setenv("GOOGLE_CLIENT_ID", "cid.apps.googleusercontent.com")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "csecret")
    monkeypatch.setenv("ALLOW_SIGNUP", "true" if allow_signup else "false")
    reset_settings_cache()


def _fake_google(monkeypatch, profile: dict):
    import httpx

    from app.platform.routers import auth as auth_router

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "oauth2.googleapis.com":
            return httpx.Response(200, json={"access_token": "tok"})
        return httpx.Response(200, json=profile)

    real = httpx.AsyncClient
    monkeypatch.setattr(auth_router.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))


async def _google_login(client, monkeypatch, profile, *, allow_signup=False):
    from urllib.parse import parse_qs, urlparse

    _google_on(monkeypatch, allow_signup)
    _fake_google(monkeypatch, profile)
    start = await client.get(f"{API}/auth/google/start?next=/agents", follow_redirects=False)
    assert start.status_code == 303 and start.headers["location"].startswith("https://accounts.google.com/")
    state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
    return await client.get(f"{API}/auth/google/callback?code=abc&state={state}", follow_redirects=False)


async def test_google_disabled_by_default(client):
    assert (await client.get(f"{API}/auth/setup")).json()["google_enabled"] is False
    r = await client.get(f"{API}/auth/google/start", follow_redirects=False)
    assert r.status_code == 303 and "error=google_disabled" in r.headers["location"]


async def test_google_signs_in_existing_user(client, tenant, monkeypatch):
    r = await _google_login(client, monkeypatch, {"email": ADMIN_EMAIL, "email_verified": True, "name": "Owner"})
    assert r.status_code == 303 and r.headers["location"] == "/agents"
    assert (await client.get(f"{API}/auth/me")).json()["user"]["email"] == ADMIN_EMAIL


async def test_google_rejects_unknown_user_without_signup(client, tenant, monkeypatch):
    r = await _google_login(client, monkeypatch, {"email": "stranger@gmail.com", "email_verified": True})
    assert "error=no_account" in r.headers["location"]
    assert (await client.get(f"{API}/auth/me")).status_code == 401


async def test_google_requires_verified_email(client, tenant, monkeypatch):
    r = await _google_login(client, monkeypatch, {"email": ADMIN_EMAIL, "email_verified": False})
    assert "error=google_unverified" in r.headers["location"]


async def test_google_first_user_becomes_platform_owner(client, tenant, monkeypatch):
    async with session_factory()() as db:
        await db.execute(delete(User))
        await db.commit()
    r = await _google_login(client, monkeypatch, {"email": "Founder@Gmail.com", "email_verified": True, "name": "Founder"})
    assert r.status_code == 303 and r.headers["location"] == "/agents"
    me = (await client.get(f"{API}/auth/me")).json()
    assert me["user"]["email"] == "founder@gmail.com" and me["user"]["role"] == "owner" and me["user"]["is_platform_admin"] is True


async def test_google_signup_creates_workspace_when_enabled(client, tenant, monkeypatch):
    r = await _google_login(client, monkeypatch, {"email": "new@acme.com", "email_verified": True, "name": "Acme Co"}, allow_signup=True)
    assert r.status_code == 303
    me = (await client.get(f"{API}/auth/me")).json()
    assert me["user"]["email"] == "new@acme.com" and me["tenant"]["slug"] == "acme-co" and me["role"] == "owner"


async def test_google_callback_rejects_bad_state(client, tenant, monkeypatch):
    _google_on(monkeypatch)
    await client.get(f"{API}/auth/google/start", follow_redirects=False)
    r = await client.get(f"{API}/auth/google/callback?code=abc&state=forged", follow_redirects=False)
    assert "error=google_state" in r.headers["location"]
