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
