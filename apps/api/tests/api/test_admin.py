"""Admin console: stats, user directory, manual subscriptions and expiry."""

from __future__ import annotations

from datetime import timedelta

from aentazo.core.db import session_factory, utcnow
from aentazo.models import Tenant
from aentazo.api.admin import expire_subscriptions
import pytest
from sqlalchemy import select

API = "/api/v1"


@pytest.fixture
async def admin(authed):
    from aentazo.models import User

    async with session_factory()() as db:
        for u in (await db.execute(select(User))).scalars():
            u.is_platform_admin = True
        await db.commit()
    return authed


async def test_admin_endpoints_require_platform_admin(client):
    for path in ("/admin/overview", "/admin/users", "/admin/subscriptions"):
        assert (await client.get(f"{API}{path}")).status_code == 401


async def test_overview_and_users(admin):
    o = (await admin.get(f"{API}/admin/overview")).json()
    assert o["totals"]["users"] >= 1 and len(o["signups_by_day"]) == 30
    assert {p["plan"] for p in o["by_plan"]} == {"free", "starter", "pro", "business", "enterprise"}
    u = (await admin.get(f"{API}/admin/users?q=owner")).json()
    assert u["total"] >= 1 and u["items"][0]["workspace"]["slug"] == "acme"
    assert (await admin.get(f"{API}/admin/users?q=nobody-here")).json()["total"] == 0


async def test_grant_complimentary_and_cash(admin):
    r = await admin.put(f"{API}/admin/subscriptions/acme", json={"plan": "pro", "source": "complimentary", "note": "friend"})
    assert r.status_code == 200 and r.json()["plan"] == "pro" and r.json()["source"] == "complimentary"
    exp = (utcnow() + timedelta(days=30)).isoformat()
    r = await admin.put(f"{API}/admin/subscriptions/acme", json={"plan": "business", "source": "cash", "amount_inr": 15000, "expires_at": exp})
    assert r.json()["plan"] == "business" and r.json()["amount_inr"] == 15000
    o = (await admin.get(f"{API}/admin/overview")).json()["totals"]
    assert o["paying"] == 1 and o["cash_collected_inr"] == 15000
    # The workspace now really has the plan's limits
    assert (await admin.get(f"{API}/auth/me")).json()["tenant"]["slug"] == "acme"
    past = (utcnow() - timedelta(days=1)).isoformat()
    assert (await admin.put(f"{API}/admin/subscriptions/acme", json={"plan": "pro", "expires_at": past})).status_code == 400
    r = await admin.put(f"{API}/admin/subscriptions/acme", json={"plan": "free"})
    assert r.json()["plan"] == "free" and r.json()["source"] == "free" and r.json()["expires_at"] is None


async def test_expired_grant_falls_back_to_free(admin):
    await admin.put(f"{API}/admin/subscriptions/acme", json={"plan": "pro", "expires_at": (utcnow() + timedelta(days=1)).isoformat()})
    async with session_factory()() as db:
        t = (await db.execute(select(Tenant).where(Tenant.slug == "acme"))).scalar_one()
        t.settings = {**t.settings, "subscription": {**t.settings["subscription"], "expires_at": (utcnow() - timedelta(hours=1)).isoformat()}}
        await db.commit()
        assert await expire_subscriptions(db) == 1
        await db.commit()
    subs = (await admin.get(f"{API}/admin/subscriptions")).json()["items"]
    assert [s for s in subs if s["slug"] == "acme"][0]["plan"] == "free"


async def test_cannot_disable_self(admin):
    me = (await admin.get(f"{API}/auth/me")).json()["user"]
    r = await admin.patch(f"{API}/admin/users/{me['id']}", json={"active": False})
    assert r.status_code == 400 and r.json()["error"]["code"] == "cannot_disable_self"


async def test_custom_limits_and_full_access(admin):
    """The admin sets how many agents / runs at once a workspace gets, or gives full access (everything unlimited)."""
    from aentazo.platform.plans import limits_of

    r = await admin.put(f"{API}/admin/subscriptions/acme", json={"plan": "starter", "limits": {"agents": 7, "concurrent_runs": -1}})
    assert r.status_code == 200, r.text
    row = r.json()
    assert row["limit_overrides"] == {"agents": 7, "concurrent_runs": -1}
    assert row["limits"]["agents"] == 7 and row["limits"]["concurrent_runs"] == -1 and row["limits"]["runs_per_day"] == 300
    assert (await admin.put(f"{API}/admin/subscriptions/acme", json={"plan": "pro", "limits": {"bogus": 1}})).status_code == 422
    assert (await admin.put(f"{API}/admin/subscriptions/acme", json={"plan": "pro", "limits": {"agents": -5}})).status_code == 422

    r = await admin.put(f"{API}/admin/subscriptions/acme", json={"plan": "free", "full_access": True, "note": "my partner"})
    row = r.json()
    assert row["full_access"] and row["source"] == "complimentary"
    assert all(v == -1 for k, v in row["limits"].items() if k != "premium_agents") and row["limits"]["premium_agents"] is True
    usage = (await admin.get(f"{API}/usage")).json()
    assert usage["plan"]["full_access"] is True and usage["plan"]["limits"]["concurrent_runs"] == -1, "the workspace sees its real limits"

    exp = (utcnow() + timedelta(days=1)).isoformat()
    await admin.put(f"{API}/admin/subscriptions/acme", json={"plan": "free", "full_access": True, "expires_at": exp})
    async with session_factory()() as db:
        t = (await db.execute(select(Tenant).where(Tenant.slug == "acme"))).scalar_one()
        t.settings = {**t.settings, "subscription": {**t.settings["subscription"], "expires_at": (utcnow() - timedelta(minutes=1)).isoformat()}}
        await db.commit()
        assert await expire_subscriptions(db) == 1
        await db.commit()
        t = (await db.execute(select(Tenant).where(Tenant.slug == "acme"))).scalar_one()
        assert limits_of(t)["concurrent_runs"] == 2, "full access ended: back to the Free plan's limits"


async def test_configured_email_becomes_platform_admin_on_sign_in(client, monkeypatch):
    from aentazo.core.config import reset_settings_cache
    from aentazo.models import User
    from tests.conftest import ADMIN_EMAIL

    monkeypatch.setenv("PLATFORM_ADMIN_EMAILS", f"someone@else.example, {ADMIN_EMAIL.upper()}")
    reset_settings_cache()
    try:
        from tests.conftest import login

        await login(client)
        me = (await client.get(f"{API}/auth/me")).json()
        assert me["user"]["is_platform_admin"] is True
        assert (await client.get(f"{API}/admin/overview")).status_code == 200
    finally:
        monkeypatch.undo()
        reset_settings_cache()
    async with session_factory()() as db:
        assert (await db.execute(select(User).where(User.email == ADMIN_EMAIL))).scalar_one().is_platform_admin is True


async def test_deleting_a_user_removes_their_workspace_and_all_its_data(authed):
    from aentazo.core.security import hash_password
    from aentazo.models import Agent, AuditLog, Membership, Session, User

    async with session_factory()() as db:
        for u in (await db.execute(select(User).where(User.role == "owner"))).scalars():
            u.is_platform_admin = True
        t = Tenant(slug="victim", name="Victim Co", plan="free", settings={})
        db.add(t)
        await db.flush()
        u = User(tenant_id=t.id, email="victim@example.com", name="V", role="owner", password_hash=hash_password("x" * 12))
        db.add(u)
        await db.flush()
        db.add(Membership(user_id=u.id, tenant_id=t.id, role="owner", status="active"))
        db.add(AuditLog(tenant_id=t.id, actor_type="user", actor_id=str(u.id), action="x", entity="y"))
        await db.commit()
        uid, tid = str(u.id), t.id
    r = await authed.delete(f"{API}/admin/users/{uid}")
    assert r.status_code == 200 and r.json()["workspaces_removed"] == 1
    async with session_factory()() as db:
        assert (await db.execute(select(User).where(User.email == "victim@example.com"))).first() is None
        assert (await db.execute(select(Tenant).where(Tenant.id == tid))).first() is None
        assert (await db.execute(select(AuditLog).where(AuditLog.tenant_id == tid))).first() is None
        assert (await db.execute(select(Membership).where(Membership.tenant_id == tid))).first() is None
        assert (await db.execute(select(Tenant).where(Tenant.slug == "acme"))).first() is not None, "other workspaces stay"
    assert (await authed.delete(f"{API}/admin/users/{uid}")).status_code == 404
    me = (await authed.get(f"{API}/auth/me")).json()["user"]
    assert (await authed.delete(f"{API}/admin/users/{me['id']}")).status_code == 400, "no self-delete"
