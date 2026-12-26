"""Platform-admin console: signup/usage stats, the user directory and manual subscription management.

There is no payment gateway. The operator grants a plan by hand: complimentary (free access), cash (paid offline),
or paid (any other manual payment), optionally until an expiry date. The terms live in `tenant.settings["subscription"]`;
`tenant.plan` stays the single source of truth for limits. Expired grants fall back to Free (worker tick + lazily here)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from aentazo.core.audit import audit
from aentazo.core.db import utcnow
from aentazo.core.deps import Principal, get_db, platform_admin
from aentazo.core.errors import ApiError, not_found
from aentazo.models import Agent, Membership, PipelineRun, Session, SiteBooking, Tenant, User
from aentazo.platform.plans import OVERRIDABLE, PLANS, UNLIMITED, limits_of
from aentazo.api.accounts import Body

router = APIRouter(prefix="/admin", tags=["admin"])

SOURCES = ("free", "complimentary", "cash", "paid")


def subscription_of(t: Tenant) -> dict[str, Any]:
    sub = dict((t.settings or {}).get("subscription") or {})
    sub.setdefault("source", "free" if (t.plan or "free") == "free" else "complimentary")
    sub.setdefault("expires_at", None)
    sub.setdefault("amount_inr", None)
    sub.setdefault("note", "")
    sub.setdefault("full_access", False)
    sub.setdefault("limits", {})
    return sub


def _expired(t: Tenant) -> bool:
    sub = subscription_of(t)
    exp = sub.get("expires_at")
    if not exp or ((t.plan or "free") == "free" and not sub.get("full_access")):
        return False
    try:
        return datetime.fromisoformat(exp) <= utcnow()
    except (ValueError, TypeError):
        return False


async def expire_subscriptions(db: AsyncSession) -> int:
    """Move workspaces whose manual grant has ended back to Free. Caller commits."""
    n = 0
    for t in (await db.execute(select(Tenant))).scalars():
        if _expired(t):
            sub = subscription_of(t)
            t.settings = {**(t.settings or {}), "subscription": {**sub, "source": "free", "expires_at": None, "full_access": False, "limits": {},
                                                                 "note": f"Expired {sub.get('expires_at')} (was {t.plan}). {sub.get('note') or ''}".strip()}}
            audit(db, tenant_id=t.id, actor_type="system", actor_id=None, action="subscription.expired", entity="tenant",
                  entity_id=t.id, detail={"was": t.plan})
            t.plan = "free"
            n += 1
    return n


def _iso(d: datetime | None) -> str | None:
    return d.isoformat() if d else None


@router.get("/overview")
async def admin_overview(_: Principal = Depends(platform_admin), db: AsyncSession = Depends(get_db)):
    if await expire_subscriptions(db):
        await db.commit()
    now = utcnow()
    async def scalar(stmt) -> int:
        return int((await db.execute(stmt)).scalar_one() or 0)

    users = await scalar(select(func.count()).select_from(User))
    day = now - timedelta(days=1)
    week = now - timedelta(days=7)
    month = now - timedelta(days=30)
    new_7d = await scalar(select(func.count()).select_from(User).where(User.created_at >= week))
    new_30d = await scalar(select(func.count()).select_from(User).where(User.created_at >= month))
    active_24h = await scalar(select(func.count()).select_from(User).where(User.last_login_at >= day))
    active_7d = await scalar(select(func.count()).select_from(User).where(User.last_login_at >= week))
    never = await scalar(select(func.count()).select_from(User).where(User.last_login_at.is_(None)))
    tenants = list((await db.execute(select(Tenant).order_by(Tenant.created_at))).scalars())

    by_plan: dict[str, int] = {k: 0 for k in PLANS}
    by_source: dict[str, int] = {k: 0 for k in SOURCES}
    cash_inr = 0
    expiring = []
    for t in tenants:
        by_plan[t.plan if t.plan in by_plan else "free"] += 1
        sub = subscription_of(t)
        by_source[sub["source"] if sub["source"] in by_source else "free"] += 1
        if (t.plan or "free") != "free" and sub["source"] in ("cash", "paid"):
            cash_inr += int(sub.get("amount_inr") or 0)
        exp = sub.get("expires_at")
        if exp and (t.plan or "free") != "free":
            try:
                if datetime.fromisoformat(exp) <= now + timedelta(days=14):
                    expiring.append({"slug": t.slug, "name": t.name, "plan": t.plan, "expires_at": exp})
            except ValueError:
                pass

    start = (now - timedelta(days=29)).replace(hour=0, minute=0, second=0, microsecond=0)
    signups = {(start + timedelta(days=i)).date().isoformat(): 0 for i in range(30)}
    logins = {k: set() for k in signups}
    for created in (await db.execute(select(User.created_at).where(User.created_at >= start))).scalars():
        signups[created.date().isoformat()] = signups.get(created.date().isoformat(), 0) + 1
    for uid, created in (await db.execute(select(Session.user_id, Session.created_at).where(Session.created_at >= start))).all():
        k = created.date().isoformat()
        if k in logins:
            logins[k].add(uid)

    runs_24h = await scalar(select(func.count()).select_from(PipelineRun).where(PipelineRun.created_at >= day))
    agents = await scalar(select(func.count()).select_from(Agent))
    recent = (await db.execute(select(User).order_by(User.created_at.desc()).limit(8))).scalars()
    return {
        "totals": {"users": users, "workspaces": len(tenants), "agents": agents, "runs_24h": runs_24h,
                   "new_users_7d": new_7d, "new_users_30d": new_30d, "active_24h": active_24h, "active_7d": active_7d,
                   "never_signed_in": never, "paying": sum(v for k, v in by_source.items() if k in ("cash", "paid")),
                   "complimentary": by_source["complimentary"], "cash_collected_inr": cash_inr},
        "by_plan": [{"plan": k, "name": PLANS[k]["name"], "count": v} for k, v in by_plan.items()],
        "by_source": by_source,
        "signups_by_day": [{"day": d, "signups": signups[d], "active": len(logins[d])} for d in signups],
        "expiring": expiring,
        "recent_users": [{"id": str(u.id), "email": u.email, "name": u.name, "created_at": _iso(u.created_at)} for u in recent],
    }


@router.get("/site-bookings")
async def site_bookings(limit: int = 100, principal: Principal = Depends(platform_admin), db: AsyncSession = Depends(get_db)):
    """Demos and consultations booked on the public website, newest slot first."""
    rows = (await db.execute(select(SiteBooking).order_by(SiteBooking.slot_start.desc()).limit(max(1, min(limit, 500))))).scalars().all()
    return {"items": [
        {"id": str(b.id), "kind": b.kind, "slot_start": b.slot_start.isoformat(), "slot_label": b.slot_label, "timezone": b.timezone,
         "name": b.name, "email": b.email, "phone": b.phone, "company": b.company, "brief": b.brief, "guests": b.guests,
         "status": b.status, "emailed": b.notified, "created_at": b.created_at.isoformat()}
        for b in rows
    ]}


@router.get("/users")
async def admin_users(q: str = "", page: int = 1, page_size: int = 25, _: Principal = Depends(platform_admin),
                      db: AsyncSession = Depends(get_db)):
    page, page_size = max(1, page), min(max(1, page_size), 100)
    stmt = select(User)
    if q.strip():
        like = f"%{q.strip().lower()}%"
        stmt = stmt.where(or_(func.lower(User.email).like(like), func.lower(func.coalesce(User.name, "")).like(like)))
    total = int((await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one())
    users = list((await db.execute(stmt.order_by(User.created_at.desc()).offset((page - 1) * page_size).limit(page_size))).scalars())
    ids = [u.id for u in users]
    runs = dict((await db.execute(
        select(User.id, func.count(PipelineRun.id)).join(PipelineRun, PipelineRun.tenant_id == User.tenant_id)
        .where(User.id.in_(ids)).group_by(User.id))).all()) if ids else {}
    ws_count = dict((await db.execute(select(Membership.user_id, func.count()).where(Membership.user_id.in_(ids), Membership.status == "active")
                                      .group_by(Membership.user_id))).all()) if ids else {}
    items = []
    for u in users:
        t = u.tenant
        items.append({"id": str(u.id), "email": u.email, "name": u.name, "role": u.role, "active": u.active,
                      "is_platform_admin": u.is_platform_admin, "created_at": _iso(u.created_at), "last_login_at": _iso(u.last_login_at),
                      "workspace": {"slug": t.slug, "name": t.name, "plan": t.plan or "free"},
                      "workspaces": int(ws_count.get(u.id, 0)), "runs": int(runs.get(u.id, 0))})
    return {"items": items, "total": total, "page": page, "page_size": page_size}


class UserPatch(Body):
    active: bool | None = None


@router.patch("/users/{user_id}")
async def admin_patch_user(user_id: str, body: UserPatch, principal: Principal = Depends(platform_admin), db: AsyncSession = Depends(get_db)):
    import uuid

    try:
        uid = uuid.UUID(user_id)
    except ValueError as exc:
        raise not_found("user") from exc
    u = (await db.execute(select(User).where(User.id == uid))).scalar_one_or_none()
    if u is None:
        raise not_found("user")
    if body.active is not None:
        if u.id == principal.user.id and not body.active:
            raise ApiError(400, "cannot_disable_self", "You can't disable your own account")
        u.active = body.active
        if not body.active:
            from sqlalchemy import delete

            await db.execute(delete(Session).where(Session.user_id == u.id))  # sign them out everywhere
        audit(db, tenant_id=u.tenant_id, actor_type="user", actor_id=principal.user.id, action="user.disabled" if not u.active else "user.enabled",
              entity="user", entity_id=u.id, detail={"email": u.email})
    await db.commit()
    return {"id": str(u.id), "active": u.active}


async def purge_tenant(db: AsyncSession, tenant_id) -> None:
    """Delete every row that belongs to a workspace, then the workspace itself. Goes through the metadata so tables
    without a foreign key (job events, execution events, ...) are cleaned too, and new tables are covered automatically."""
    from sqlalchemy import delete

    from aentazo.core.db import Base

    for table in reversed(Base.metadata.sorted_tables):
        if table.name != "tenants" and "tenant_id" in table.c:
            await db.execute(delete(table).where(table.c.tenant_id == tenant_id))
    await db.execute(delete(Tenant).where(Tenant.id == tenant_id))


@router.delete("/users/{user_id}")
async def admin_delete_user(user_id: str, principal: Principal = Depends(platform_admin), db: AsyncSession = Depends(get_db)):
    """Remove a user and everything that is theirs: sessions, memberships and every workspace only they use
    (agents, runs, content, datasets, connections, leads, keys, audit log). Workspaces shared with other people stay."""
    import uuid

    from sqlalchemy import delete

    try:
        uid = uuid.UUID(user_id)
    except ValueError as exc:
        raise not_found("user") from exc
    u = (await db.execute(select(User).where(User.id == uid))).scalar_one_or_none()
    if u is None:
        raise not_found("user")
    if u.id == principal.user.id:
        raise ApiError(400, "cannot_delete_self", "You can't delete your own account")
    if u.is_platform_admin:
        raise ApiError(400, "cannot_delete_admin", "Platform admins can't be deleted here")
    email, home = u.email, u.tenant_id

    member_of = list((await db.execute(select(Membership.tenant_id).where(Membership.user_id == u.id))).scalars())
    purge: list = []
    for tid in set(member_of) | {home}:
        others_member = (await db.execute(select(func.count()).select_from(Membership).where(
            Membership.tenant_id == tid, Membership.user_id != u.id, Membership.status == "active"))).scalar_one()
        others_home = (await db.execute(select(func.count()).select_from(User).where(User.tenant_id == tid, User.id != u.id))).scalar_one()
        if not others_member and not others_home:
            purge.append(tid)
    audit(db, tenant_id=principal.tenant_id, actor_type="user", actor_id=principal.user.id, action="user.deleted", entity="user",
          entity_id=uid, detail={"email": email, "workspaces_removed": len(purge)})
    await db.execute(delete(Session).where(Session.user_id == u.id))
    await db.execute(delete(Membership).where(Membership.user_id == u.id))
    await db.execute(delete(User).where(User.id == u.id))
    for tid in purge:
        await purge_tenant(db, tid)
    await db.commit()
    return {"deleted": True, "email": email, "workspaces_removed": len(purge)}


def _sub_row(t: Tenant, owner: User | None, runs_24h: int, members: int) -> dict[str, Any]:
    sub = subscription_of(t)
    return {"slug": t.slug, "name": t.name, "status": t.status or "active", "plan": t.plan or "free", "source": sub["source"],
            "expires_at": sub["expires_at"], "amount_inr": sub["amount_inr"], "note": sub["note"],
            "full_access": bool(sub.get("full_access")), "limit_overrides": dict(sub.get("limits") or {}), "limits": limits_of(t),
            "updated_at": sub.get("updated_at"), "created_at": _iso(t.created_at),
            "owner": {"email": owner.email, "name": owner.name} if owner else None, "members": members, "runs_24h": runs_24h}


@router.get("/subscriptions")
async def admin_subscriptions(_: Principal = Depends(platform_admin), db: AsyncSession = Depends(get_db)):
    if await expire_subscriptions(db):
        await db.commit()
    tenants = list((await db.execute(select(Tenant).order_by(Tenant.created_at.desc()))).scalars())
    owners: dict[Any, User] = {}
    for u in (await db.execute(select(User).order_by(User.created_at.desc()))).scalars():
        if u.role == "owner":
            owners[u.tenant_id] = u
    members = dict((await db.execute(select(Membership.tenant_id, func.count()).where(Membership.status == "active").group_by(Membership.tenant_id))).all())
    runs = dict((await db.execute(select(PipelineRun.tenant_id, func.count()).where(PipelineRun.created_at >= utcnow() - timedelta(days=1))
                                  .group_by(PipelineRun.tenant_id))).all())
    plans = [{"key": k, "name": p["name"], "price_inr_month": p["price_inr_month"], "limits": p["limits"]} for k, p in PLANS.items()]
    return {"plans": plans, "items": [_sub_row(t, owners.get(t.id), int(runs.get(t.id, 0)), int(members.get(t.id, 0))) for t in tenants]}


class SubscriptionIn(Body):
    plan: Literal["free", "starter", "pro", "business", "enterprise"]
    source: Literal["free", "complimentary", "cash", "paid"] = "complimentary"
    expires_at: datetime | None = None
    amount_inr: int | None = Field(default=None, ge=0, le=100_000_000)
    note: str = Field(default="", max_length=500)
    # Everything unlimited, every agent available (no plan limit applies).
    full_access: bool = False
    # Per-workspace limits on top of the plan: agents, concurrent_runs, runs_per_day, records, members,
    # api_calls_per_day. -1 = unlimited; a missing / null key = the plan's value.
    limits: dict[str, int | None] = Field(default_factory=dict)


@router.put("/subscriptions/{slug}")
async def admin_set_subscription(slug: str, body: SubscriptionIn, principal: Principal = Depends(platform_admin),
                                 db: AsyncSession = Depends(get_db)):
    t = (await db.execute(select(Tenant).where(Tenant.slug == slug))).scalar_one_or_none()
    if t is None:
        raise not_found("workspace")
    granted = body.plan != "free" or body.full_access
    source = "free" if not granted else (body.source if body.source != "free" else "complimentary")
    exp = body.expires_at if granted else None
    if exp is not None:
        exp = exp.replace(tzinfo=UTC) if exp.tzinfo is None else exp.astimezone(UTC)
        if exp <= utcnow():
            raise ApiError(400, "expiry_in_past", "The expiry date must be in the future")
    bad = [k for k in body.limits if k not in OVERRIDABLE]
    if bad:
        raise ApiError(422, "unknown_limit", f"Not a limit you can set: {', '.join(bad)}")
    limits = {k: int(v) for k, v in body.limits.items() if v is not None}
    if any(v < UNLIMITED for v in limits.values()):
        raise ApiError(422, "invalid_limit", "A limit is a number of 0 or more, or -1 for unlimited")
    old = t.plan
    t.plan = body.plan
    t.settings = {**(t.settings or {}), "subscription": {
        "source": source, "expires_at": _iso(exp), "amount_inr": body.amount_inr if source in ("cash", "paid") else None,
        "note": body.note.strip(), "updated_at": utcnow().isoformat(), "updated_by": principal.user.email,
        "full_access": body.full_access, "limits": limits}}
    audit(db, tenant_id=t.id, actor_type="user", actor_id=principal.user.id, action="subscription.updated", entity="tenant", entity_id=t.id,
          detail={"plan": body.plan, "was": old, "source": source, "expires_at": _iso(exp), "amount_inr": body.amount_inr,
                  "full_access": body.full_access, "limits": limits})
    await db.commit()
    owner = (await db.execute(select(User).where(User.tenant_id == t.id, User.role == "owner").order_by(User.created_at).limit(1))).scalar_one_or_none()
    return _sub_row(t, owner, 0, 0)
