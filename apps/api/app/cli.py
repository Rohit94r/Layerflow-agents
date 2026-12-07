"""Operator CLI: `python -m app.cli <command>`.

  migrate          alembic upgrade head (run before anything else on a new database)
  bootstrap        idempotent: the platform's home workspace + the first owner from ADMIN_EMAIL/ADMIN_PASSWORD
  create-admin     --email --password [--name]   create (or reset the password of) a platform owner
  create-client    --name [--slug] [--domain] [--rooms seo,leads]   new client workspace, rooms installed
  install-room     --workspace <slug> --room seo|leads              install (or upgrade) a room in a workspace
  drain            process queued jobs until the queue is empty (no long-running worker)
  reset-runs       --yes  delete run history, jobs and logs (keeps workspaces, agents, content, leads)
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.db import dispose_engine, session_factory
from app.core.logging import configure_logging
from app.core.security import hash_password
from app.models import Tenant, User


def _print(obj) -> None:
    print(json.dumps(obj, indent=2, default=str))


async def ensure_tenant(slug: str | None = None) -> Tenant:
    """The platform's home workspace (TENANT_DEFAULT): where the operator's own account lives."""
    s = get_settings()
    slug = slug or s.tenant_default
    async with session_factory()() as db:
        tenant = (await db.execute(select(Tenant).where(Tenant.slug == slug))).scalar_one_or_none()
        if tenant is None:
            tenant = Tenant(slug=slug, name=s.platform_name, timezone="Asia/Kolkata", settings={}, industry="other",
                            modules=["pipelines", "datasets"])
            db.add(tenant)
            print(f"created home workspace '{slug}'")
        await db.commit()
        await db.refresh(tenant)
        return tenant


# Run-history tables in delete order. Workspaces, users, agents, workflows, connections, content and leads stay.
RUN_TABLES = ("execution_events", "model_runs", "job_events", "jobs", "worker_heartbeats")


async def reset_runs() -> dict[str, int]:
    """Delete run history and logs. Stop the API and worker first."""
    from sqlalchemy import text

    deleted: dict[str, int] = {}
    async with session_factory()() as db:
        for table in RUN_TABLES:
            count = (await db.execute(text(f'SELECT count(*) FROM "{table}"'))).scalar_one()
            await db.execute(text(f'DELETE FROM "{table}"'))
            deleted[table] = int(count)
        await db.commit()
    return deleted


async def create_user(tenant: Tenant, email: str, password: str, *, name: str | None = None, role: str = "owner", update: bool = True,
                      may_be_platform_admin: bool = True) -> str:
    if len(password) < 10:
        raise SystemExit("Password must be at least 10 characters")
    async with session_factory()() as db:
        user = (await db.execute(select(User).where(User.tenant_id == tenant.id, func.lower(User.email) == email.lower()))).scalar_one_or_none()
        # The first owner on an instance operates the platform (may open every client workspace).
        no_admin = may_be_platform_admin and (
            await db.execute(select(User.id).where(User.is_platform_admin.is_(True)).limit(1))).scalar_one_or_none() is None
        if user is None:
            from app.core.permissions import LEGACY_ROLE
            from app.models import Membership

            user = User(tenant_id=tenant.id, email=email.lower(), name=name, role=role, password_hash=hash_password(password),
                        is_platform_admin=no_admin and role == "owner")
            db.add(user)
            await db.flush()
            db.add(Membership(user_id=user.id, tenant_id=tenant.id, role=LEGACY_ROLE.get(role, "viewer"), status="active"))
            await db.commit()
            return "created"
        if update:
            user.password_hash = hash_password(password)
            user.role = role
            user.active = True
            if no_admin and role == "owner":
                user.is_platform_admin = True
            if name:
                user.name = name
            await db.commit()
            return "updated"
        return "exists"


async def bootstrap() -> None:
    s = get_settings()
    tenant = await ensure_tenant()
    if s.admin_email and s.admin_password:
        async with session_factory()() as db:
            count = (await db.execute(select(func.count()).select_from(User))).scalar_one()
        if count == 0:
            print(f"admin {s.admin_email}: {await create_user(tenant, s.admin_email, s.admin_password, role='owner', update=False)}")
        else:
            print("users exist; ADMIN_EMAIL not applied (use create-admin to reset a password)")
    else:
        print("ADMIN_EMAIL/ADMIN_PASSWORD not set: open the dashboard and create the first owner on the login page, "
              "or run: python -m app.cli create-admin --email … --password …")


async def create_client(name: str, slug: str | None, domain: str | None, rooms: list[str], *, plan: str | None = None,
                        owner_email: str | None = None, owner_password: str | None = None) -> dict:
    """Create a client workspace, install rooms into it and (optionally) give the client an owner login.
    Without --plan, the smallest plan whose agent limit fits the rooms is used."""
    from app.platform.plans import PLANS
    from app.platform.routers.workspaces import DEFAULT_MODULES, slugify
    from app.rooms import ROOMS, install_room

    unknown = [r for r in rooms if r not in ROOMS]
    if unknown:
        raise SystemExit(f"unknown room(s) {unknown}; rooms: {', '.join(ROOMS)}")
    if owner_email and len(owner_password or "") < 10:
        raise SystemExit("--owner-password (at least 10 characters) is required with --owner-email")
    need = sum(len(ROOMS[r].agents) for r in rooms)
    if plan is None:
        plan = next((k for k, p in PLANS.items() if p["limits"]["agents"] >= need), "enterprise")
    if plan not in PLANS:
        raise SystemExit(f"unknown plan '{plan}'; plans: {', '.join(PLANS)}")
    domain = (domain or "").removeprefix("https://").removeprefix("http://").strip("/") or None
    async with session_factory()() as db:
        slug = slug or slugify(name, max_words=4).strip("-")[:40]
        if (await db.execute(select(Tenant).where(Tenant.slug == slug))).scalar_one_or_none() is not None:
            raise SystemExit(f"workspace '{slug}' already exists")
        tenant = Tenant(slug=slug, name=name, domain=domain, website=f"https://{domain}" if domain else None, timezone="Asia/Kolkata",
                        settings={"brand": {"name": name, "short_name": name[:24]}}, industry="other", modules=list(DEFAULT_MODULES), plan=plan)
        db.add(tenant)
        await db.flush()
        out: dict = {"workspace": slug, "plan": plan, "rooms": {}}
        for room in rooms:
            out["rooms"][room] = await install_room(db, tenant, room, by="cli")
        await db.commit()
    if owner_email:
        result = await create_user(tenant, owner_email, owner_password, role="owner", update=False, may_be_platform_admin=False)
        out["owner"] = f"{owner_email}: {result}"
    return out


async def install_room_cli(workspace: str, room: str) -> dict:
    from app.rooms import install_room

    async with session_factory()() as db:
        tenant = (await db.execute(select(Tenant).where(Tenant.slug == workspace))).scalar_one_or_none()
        if tenant is None:
            raise SystemExit(f"no workspace '{workspace}'")
        out = await install_room(db, tenant, room)
        await db.commit()
    return out


async def drain() -> None:
    from app.worker import Worker

    w = Worker()
    try:
        n = await w.drain()
    finally:
        await w.fetcher.close()
    print(f"processed {n} job(s)")


def migrate() -> None:
    from alembic.config import Config

    from alembic import command

    cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    cfg.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    command.upgrade(cfg, "head")


def main(argv: list[str] | None = None) -> None:
    configure_logging(get_settings().log_level)
    p = argparse.ArgumentParser(prog="python -m app.cli", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("migrate")
    sub.add_parser("bootstrap")
    sub.add_parser("drain")
    ca = sub.add_parser("create-admin")
    ca.add_argument("--email", required=True)
    ca.add_argument("--password", required=True)
    ca.add_argument("--name")
    cc = sub.add_parser("create-client")
    cc.add_argument("--name", required=True)
    cc.add_argument("--slug")
    cc.add_argument("--domain")
    cc.add_argument("--rooms", default="seo,leads", help="comma-separated room keys (seo, leads); empty for none")
    cc.add_argument("--plan", help="free | starter | pro | business | enterprise (default: smallest plan that fits the rooms)")
    cc.add_argument("--owner-email", help="give the client a login (owner of this workspace)")
    cc.add_argument("--owner-password")
    ir = sub.add_parser("install-room")
    ir.add_argument("--workspace", required=True)
    ir.add_argument("--room", required=True)
    rr = sub.add_parser("reset-runs")
    rr.add_argument("--yes", action="store_true", help="required: confirm the destructive reset")
    args = p.parse_args(argv)

    async def _run() -> None:
        try:
            if args.cmd == "bootstrap":
                await bootstrap()
            elif args.cmd == "create-admin":
                tenant = await ensure_tenant()
                print(f"{args.email}: {await create_user(tenant, args.email, args.password, name=args.name, role='owner')}")
            elif args.cmd == "create-client":
                rooms = [r.strip() for r in args.rooms.split(",") if r.strip()]
                _print(await create_client(args.name, args.slug, args.domain, rooms, plan=args.plan,
                                           owner_email=args.owner_email, owner_password=args.owner_password))
            elif args.cmd == "install-room":
                _print(await install_room_cli(args.workspace, args.room))
            elif args.cmd == "reset-runs":
                if not args.yes:
                    raise SystemExit("refusing to delete run history without --yes (stop the API and worker first)")
                _print({k: v for k, v in (await reset_runs()).items() if v})
            elif args.cmd == "drain":
                await drain()
        finally:
            await dispose_engine()

    if args.cmd == "migrate":
        migrate()
        return
    asyncio.run(_run())


if __name__ == "__main__":
    main(sys.argv[1:])
