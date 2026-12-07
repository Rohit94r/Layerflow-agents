"""Accounts and instance basics: login / me / logout, login rate limit, first-run setup, CSRF on mutations, role
checks on settings, the public health check, versioned prompts with one-click rollback, model settings."""

from __future__ import annotations

from sqlalchemy import delete

from aentazo.core.db import session_factory
from aentazo.models import User
from tests.conftest import ADMIN_EMAIL, ADMIN_PASSWORD, login

API = "/api/v1"


async def test_login_me_logout(client):
    r = await client.post(f"{API}/auth/login", json={"email": ADMIN_EMAIL, "password": "wrong-password"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "invalid_credentials"
    await login(client)
    me = (await client.get(f"{API}/auth/me")).json()
    assert me["user"]["role"] == "owner" and me["tenant"]["slug"] == "acme" and me["provider"] == "mock"
    assert (await client.post(f"{API}/auth/logout")).status_code == 200
    assert (await client.get(f"{API}/auth/me")).status_code == 401


async def test_session_status_is_public_and_quiet(client):
    assert (await client.get(f"{API}/auth/session")).json() == {"authenticated": False}
    await login(client)
    assert (await client.get(f"{API}/auth/session")).json() == {"authenticated": True}
    assert (await client.post(f"{API}/auth/logout")).status_code == 200
    assert (await client.get(f"{API}/auth/session")).json() == {"authenticated": False}


async def test_login_rate_limit(client):
    for _ in range(5):
        await client.post(f"{API}/auth/login", json={"email": ADMIN_EMAIL, "password": "nope-nope-nope"})
    r = await client.post(f"{API}/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD})
    assert r.status_code == 429


async def test_first_run_setup_creates_only_owner(client, tenant):
    async with session_factory()() as db:
        await db.execute(delete(User))
        await db.commit()
    assert (await client.get(f"{API}/auth/setup")).json()["needs_setup"] is True
    r = await client.post(f"{API}/auth/setup", json={"name": "Founder", "email": "founder@acme.example", "password": "a-long-password"})
    assert r.status_code == 200 and r.json()["user"]["role"] == "owner"
    assert (await client.get(f"{API}/auth/me")).json()["user"]["email"] == "founder@acme.example"
    again = await client.post(f"{API}/auth/setup", json={"email": "x@acme.example", "password": "a-long-password"})
    assert again.status_code == 409 and again.json()["error"]["code"] == "setup_complete"
    assert (await client.get(f"{API}/auth/setup")).json()["needs_setup"] is False


async def test_setup_rejects_short_password(client, tenant):
    async with session_factory()() as db:
        await db.execute(delete(User))
        await db.commit()
    r = await client.post(f"{API}/auth/setup", json={"email": "x@acme.example", "password": "short"})
    assert r.status_code == 422


async def test_csrf_required_on_mutations(authed):
    token = authed.headers.pop("X-CSRF-Token")
    r = await authed.post(f"{API}/settings/models", json={})
    assert r.status_code == 403 and r.json()["error"]["code"] == "csrf_failed"
    authed.headers["X-CSRF-Token"] = token
    assert (await authed.post(f"{API}/settings/models", json={})).status_code == 200


async def test_reviewer_cannot_change_settings(client):
    await login(client, "reviewer@acme.example")
    r = await client.post(f"{API}/settings/models", json={"fast": "llama3.2:3b"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "permission_denied"


async def test_health_public(client):
    body = (await client.get(f"{API}/health")).json()
    assert body["checks"]["database"]["status"] == "ok" and body["checks"]["database"]["backend"] == "sqlite"
    assert body["checks"]["model"]["provider"] == "mock"
    assert body["checks"]["worker"]["status"] == "down"  # no worker heartbeat yet — reported, not hidden


async def test_prompt_versioning_and_rollback(authed):
    prompts = (await authed.get(f"{API}/settings/prompts")).json()["items"]
    assert any(p["key"] == "agents/section_write" for p in prompts)
    assert not any(p["key"].startswith(("persona/", "style/", "categories/", "system/")) for p in prompts), "no newsroom prompts"
    base = (await authed.get(f"{API}/settings/prompts/agents/section_write")).json()
    r = await authed.put(f"{API}/settings/prompts/agents/section_write", json={"body": base["active"]["body"] + "\n\nExtra rule: be brief.",
                                                                                "note": "test"})
    v = r.json()
    assert v["active"]["source"] == "db" and v["active"]["version"] != base["active"]["version"]
    r = await authed.post(f"{API}/settings/prompts/agents/section_write/activate", json={"version_id": "file"})
    assert r.json()["active"]["source"] == "file"  # one-click rollback


async def test_workspace_model_overrides(authed):
    out = (await authed.post(f"{API}/settings/models", json={"writer": "qwen2.5:3b-instruct"})).json()
    assert out["workspace"]["writer"] == "qwen2.5:3b-instruct" and out["effective"]["writer"] == "qwen2.5:3b-instruct"
    assert out["effective"]["fast"] == out["defaults"]["fast"]
