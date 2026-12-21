"""Website bookings: the public demo/consultation form stores a booking, validates it and lists it for platform admins."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select

from aentazo.core.db import session_factory, utcnow
from aentazo.core.ratelimit import limiter
from aentazo.models import SiteBooking, User

URL = "/api/public/v1/site/bookings"


def payload(**over):
    slot = (utcnow() + timedelta(days=2)).replace(microsecond=0).isoformat()
    body = {
        "kind": "Demo", "slot_start": slot, "slot_label": "Mon, 21 Dec · 9:00 AM – 9:30 AM IST", "timezone": "Asia/Kolkata",
        "name": "Asha Rao", "email": "asha@example.com", "phone": "+91 98765 43210", "company": "Acme", "brief": "Invoices to Tally",
        "guests": ["cto@example.com", "not-an-email"], "page": "https://anetazo.example/",
    }
    body.update(over)
    return body


@pytest.fixture(autouse=True)
def _reset_limits():
    limiter.reset()


async def test_booking_is_stored_and_duplicates_collapse(client):
    r = await client.post(URL, json=payload())
    assert r.status_code == 201 and r.json()["ok"] is True
    again = await client.post(URL, json=payload())
    assert again.json()["id"] == r.json()["id"]
    async with session_factory()() as db:
        rows = (await db.execute(select(SiteBooking))).scalars().all()
    assert len(rows) == 1
    assert rows[0].guests == ["cto@example.com"] and rows[0].email == "asha@example.com" and rows[0].kind == "Demo"


@pytest.mark.parametrize("over,code", [
    ({"email": "nope"}, "invalid_email"),
    ({"phone": "123"}, "invalid_phone"),
    ({"slot_start": "tomorrow"}, "invalid_slot"),
    ({"slot_start": "2020-01-01T09:00:00+05:30"}, "invalid_slot"),
])
async def test_booking_validation(client, over, code):
    r = await client.post(URL, json=payload(**over))
    assert r.status_code == 422
    assert r.json()["error"]["code"] == code


async def test_spam_trap_pretends_success_and_stores_nothing(client):
    r = await client.post(URL, json=payload(website="http://spam.example"))
    assert r.status_code == 201
    async with session_factory()() as db:
        assert (await db.execute(select(SiteBooking))).first() is None


async def test_booking_is_rate_limited(client):
    for i in range(6):
        assert (await client.post(URL, json=payload(email=f"p{i}@example.com"))).status_code == 201
    assert (await client.post(URL, json=payload(email="p7@example.com"))).status_code == 429


async def test_admin_lists_bookings(client, authed):
    assert (await client.post(URL, json=payload())).status_code == 201
    async with session_factory()() as db:
        for u in (await db.execute(select(User))).scalars():
            u.is_platform_admin = True
        await db.commit()
    r = await authed.get("/api/v1/admin/site-bookings")
    assert r.status_code == 200
    item = r.json()["items"][0]
    assert item["name"] == "Asha Rao" and item["phone"] == "+91 98765 43210" and item["emailed"] is False
