"""Rooms: the products clients buy. Each room is a ready-made team of agents installed into a client's workspace.

  seo.py    SEO Room   keywords -> reviewed, scheduled articles -> site audit + daily published-content check
  leads.py  Lead Room  find companies -> qualify -> save -> personal emails approved in Outreach -> follow-ups
  base.py   the Room definition and the shared (idempotent) installer

To add a room: write app/rooms/<name>.py with a Room, add it to ROOMS below, and document it in docs/rooms/.
Installs are recorded per workspace in KV state under "room:<key>" ({version, at, by})."""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import utcnow
from app.models import Tenant
from app.platform.kv import kv_get, kv_set
from app.rooms.base import Room, install
from app.rooms.leads import LEAD_ROOM
from app.rooms.seo import SEO_ROOM

ROOMS: dict[str, Room] = {r.key: r for r in (SEO_ROOM, LEAD_ROOM)}


async def installed_info(db: AsyncSession, tenant: Tenant, key: str) -> dict[str, Any] | None:
    return await kv_get(db, tenant.id, f"room:{key}")


async def room_out(db: AsyncSession, tenant: Tenant, key: str) -> dict[str, Any]:
    return ROOMS[key].out(await installed_info(db, tenant, key))


async def install_room(db: AsyncSession, tenant: Tenant, key: str, inputs: dict[str, Any] | None = None, *,
                       by: str | None = None, check_quota: bool = True) -> dict[str, Any]:
    """Install (or top up) a room in `tenant`. Returns counts of what was created and the names that already existed.
    Caller commits."""
    if key not in ROOMS:
        raise KeyError(key)
    room = ROOMS[key]
    result = await install(db, tenant, room, inputs, check_quota=check_quota)
    await kv_set(db, tenant.id, f"room:{key}", {"version": room.version, "at": utcnow().isoformat(), "by": by})
    return {"datasets": len(result["datasets"]), "agents": len(result["agents"]), "pipelines": len(result["pipelines"]),
            "skipped": result["skipped"]}


__all__ = ["ROOMS", "Room", "install_room", "installed_info", "room_out"]
