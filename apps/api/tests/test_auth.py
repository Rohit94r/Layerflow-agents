"""Auth, CSRF, roles, rate limits and the public health check."""

from __future__ import annotations

from sqlalchemy import delete

from app.core.db import session_factory
from app.models import User
from tests.conftest import ADMIN_PASSWORD, login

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
