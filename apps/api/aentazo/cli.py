"""Operator CLI: `python -m aentazo.cli <command>`.

  migrate          alembic upgrade head (uses DATABASE_URL_DIRECT for Neon when set, else DATABASE_URL)
  bootstrap        idempotent: the operator's home workspace (config/tenants/<TENANT_DEFAULT>.json), the first admin from
                   ADMIN_EMAIL / ADMIN_PASSWORD when no user exists yet, and the CollegeApplier sample when SEED_SAMPLE=true
  create-admin     --email --password [--name] [--role owner|editor|reviewer]   create or reset a user of the home workspace
  seed-sample      idempotent: the CollegeApplier sample project (SEO Room + Lead Room, SAMPLE-labelled colleges)
                   [--admin-email you@example.com] gives that user access to it
  doctor           check the agent registry (manifests, teams, runners, contracts, prompts) and the model settings
  drain            process queued jobs until the queue is empty (no long-running worker)
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from sqlalchemy import func, select

from aentazo.core.config import get_settings
from aentazo.core.db import dispose_engine, session_factory
from aentazo.core.logging import configure_logging
from aentazo.core.security import hash_password
from aentazo.models import Tenant, User
from aentazo.services.tenant_settings import deep_merge


def _print(obj) -> None:
    print(json.dumps(obj, indent=2, default=str))


async def ensure_tenant(slug: str | None = None) -> Tenant:
    """The operator's home workspace (config/tenants/<slug>.json when present). Settings edited in the dashboard are
    never overwritten; keys added to the seed file later are filled in."""
    s = get_settings()
    slug = slug or s.tenant_default
    path = s.config_dir / "tenants" / f"{slug}.json"
    seed = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"slug": slug, "name": slug.capitalize(), "settings": {}}
    async with session_factory()() as db:
        tenant = (await db.execute(select(Tenant).where(Tenant.slug == slug))).scalar_one_or_none()
        if tenant is None:
            tenant = Tenant(slug=slug, name=seed.get("name", slug), domain=seed.get("domain"), timezone=seed.get("timezone", "Asia/Kolkata"),
                            settings=seed.get("settings", {}))
            db.add(tenant)
            print(f"created workspace '{slug}'")
        else:
            tenant.settings = deep_merge(seed.get("settings", {}), tenant.settings or {})
        if not tenant.modules:
            tenant.modules = list(seed.get("modules") or ["pipelines", "datasets", "teams"])
            tenant.industry = seed.get("industry", tenant.industry or "other")
            tenant.brand_color = seed.get("brand_color", tenant.brand_color or "#0f766e")
            tenant.plan = seed.get("plan", tenant.plan or "free")
        await db.commit()
        await db.refresh(tenant)
        return tenant


async def create_user(tenant: Tenant, email: str, password: str, *, name: str | None = None, role: str = "owner", update: bool = True) -> str:
    if len(password) < 10:
        raise SystemExit("Password must be at least 10 characters")
    async with session_factory()() as db:
        user = (await db.execute(select(User).where(User.tenant_id == tenant.id, func.lower(User.email) == email.lower()))).scalar_one_or_none()
        # The first owner on an instance operates the platform (may open every provider workspace).
        no_admin = (await db.execute(select(User.id).where(User.is_platform_admin.is_(True)).limit(1))).scalar_one_or_none() is None
        if user is None:
            from aentazo.core.permissions import LEGACY_ROLE
            from aentazo.models import Membership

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
        print("ADMIN_EMAIL/ADMIN_PASSWORD not set; create one with: python -m aentazo.cli create-admin --email … --password …")
    if s.seed_sample:
        from aentazo.sample.collegeapplier import seed_collegeapplier

        report = await seed_collegeapplier(admin_email=s.admin_email or None)
        print(f"sample project '{report['workspace']}': {'created' if report['created'] else 'already there'}")


async def drain() -> None:
    from aentazo.worker import Worker

    w = Worker()
    try:
        n = await w.drain()
    finally:
        await w.fetcher.close()
    print(f"processed {n} job(s)")


def doctor() -> bool:
    """Static checks a deploy should pass before serving clients. Prints a short report; False on any problem."""
    from aentazo.core.db import normalize_url
    from aentazo.harness.contracts import load_contract
    from aentazo.harness.registry import get_registry

    s = get_settings()
    reg = get_registry()
    problems = list(reg.problems) + reg.check_runners()
    for m in reg.agents.values():
        if load_contract(m.output_ref) is None:
            problems.append(f"{m.key}: contract {m.contract} missing or has no 'output'")
        if m.uses_model and m.model != "embed" and not (s.prompts_dir / "agents" / f"{m.key}.md").is_file():
            problems.append(f"{m.key}: prompt file prompts/agents/{m.key}.md missing")
    if s.is_production and s.model_provider.lower() == "mock":
        problems.append("MODEL_PROVIDER=mock in production")
    url, connect = normalize_url(s.database_url)
    db_kind = "SQLite (offline)" if url.startswith("sqlite") else ("Neon" if ".neon.tech" in url else "PostgreSQL")
    print(f"database: {db_kind}" + (" · pooled (PgBouncer-safe statements)" if "statement_cache_size" in connect else "")
          + (" · SSL" if connect.get("ssl") else ""))
    print(f"teams: {', '.join(t.key for t in reg.ordered_teams())}")
    print(f"primary agents: {len(reg.primaries())} · sub-agents: {len(reg.subagents())}")
    print(f"model provider: {s.model_provider} · fast={s.model_fast} · writer={s.model_writer} · embed={s.model_embed}"
          + (f" · vision={s.model_vision}" if s.model_vision else ""))
    for p in problems:
        print(f"PROBLEM: {p}")
    print("OK" if not problems else f"{len(problems)} problem(s)")
    return not problems


def migrate() -> None:
    from alembic.config import Config

    from alembic import command

    cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    cfg.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    command.upgrade(cfg, "head")


def main(argv: list[str] | None = None) -> None:
    configure_logging(get_settings().log_level)
    p = argparse.ArgumentParser(prog="python -m aentazo.cli", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("migrate")
    sub.add_parser("bootstrap")
    ca = sub.add_parser("create-admin")
    ca.add_argument("--email", required=True)
    ca.add_argument("--password", required=True)
    ca.add_argument("--name")
    ca.add_argument("--role", default="owner", choices=["owner", "editor", "reviewer"])
    sp = sub.add_parser("seed-sample")
    sp.add_argument("--admin-email", help="user who gets owner access to the sample workspace (default: the platform admin)")
    sub.add_parser("doctor")
    sub.add_parser("drain")
    args = p.parse_args(argv)

    if args.cmd == "migrate":
        migrate()
        return
    if args.cmd == "doctor":
        if not doctor():
            raise SystemExit(1)
        return

    async def _run() -> None:
        try:
            if args.cmd == "bootstrap":
                await bootstrap()
            elif args.cmd == "create-admin":
                tenant = await ensure_tenant()
                print(f"{args.email}: {await create_user(tenant, args.email, args.password, name=args.name, role=args.role)}")
            elif args.cmd == "seed-sample":
                from aentazo.sample.collegeapplier import seed_collegeapplier

                await ensure_tenant()
                _print(await seed_collegeapplier(admin_email=args.admin_email))
            elif args.cmd == "drain":
                await drain()
        finally:
            await dispose_engine()

    asyncio.run(_run())


if __name__ == "__main__":
    main(sys.argv[1:])
