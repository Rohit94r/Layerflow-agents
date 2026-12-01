"""`python -m aentazo.cli seed-sample` — the CollegeApplier sample project (config/samples/collegeapplier.yaml).

Creates (idempotently) the `collegeapplier` workspace, its SAMPLE colleges dataset (fictional names, illustrative
figures, labelled as such), and activates the SEO Room and the Lead Room with the sample settings. It creates no
runs, no content, no leads and no activity: everything you then see in the rooms comes from runs you start."""

from __future__ import annotations

from typing import Any

import yaml
from sqlalchemy import select

from aentazo.harness.install import activate_team
from aentazo.core.config import get_settings
from aentazo.core.db import session_factory
from aentazo.models import Dataset, Membership, Tenant, User

SAMPLE_PATH = ("samples", "collegeapplier.yaml")


def load_spec() -> dict[str, Any]:
    path = get_settings().config_dir.joinpath(*SAMPLE_PATH)
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def _applicable(spec_overrides: dict[str, dict[str, Any]]) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Keep only settings the installed agents really have (manifests evolve; the sample must not break them)."""
    from aentazo.platform.catalog import AGENT_KINDS

    out: dict[str, dict[str, Any]] = {}
    dropped: list[str] = []
    for kind, cfg in (spec_overrides or {}).items():
        info = AGENT_KINDS.get(kind)
        if info is None:
            dropped.append(f"{kind}.*")
            continue
        keys = {f["key"] for f in info.config_schema}
        out[kind] = {k: v for k, v in (cfg or {}).items() if k in keys}
        dropped += [f"{kind}.{k}" for k in (cfg or {}) if k not in keys]
    return out, dropped


async def seed_collegeapplier(*, admin_email: str | None = None) -> dict[str, Any]:
    from aentazo.platform.datasets import upsert_record

    spec = load_spec()
    ws = spec["workspace"]
    report: dict[str, Any] = {"workspace": ws["slug"], "created": False, "records_added": 0, "teams": [], "ignored_settings": []}
    async with session_factory()() as db:
        t = (await db.execute(select(Tenant).where(Tenant.slug == ws["slug"]))).scalar_one_or_none()
        if t is None:
            t = Tenant(slug=ws["slug"], name=ws["name"], domain=ws.get("domain"), timezone=ws.get("timezone", "Asia/Kolkata"),
                       industry=ws.get("industry", "education"), brand_color=ws.get("brand_color", "#0f766e"), modules=["pipelines", "teams"],
                       plan=ws.get("plan", "business"), website=f"https://{ws['domain']}" if ws.get("domain") else None,
                       settings={"brand": {"name": ws["name"], "short_name": ws["name"],
                                           "site_url": f"https://{ws['domain']}" if ws.get("domain") else ""},
                                 "sample_project": True})
            db.add(t)
            await db.flush()
            report["created"] = True

        existing = {d.slug: d for d in (await db.execute(select(Dataset).where(Dataset.tenant_id == t.id))).scalars()}
        for ds_spec in spec.get("datasets") or []:
            ds = existing.get(ds_spec["slug"])
            if ds is None:
                ds = Dataset(tenant_id=t.id, name=ds_spec["name"], slug=ds_spec["slug"], description=ds_spec.get("description", ""),
                             key_field=ds_spec["key_field"], fields=[dict(f) for f in ds_spec["fields"]], public=False)
                db.add(ds)
                await db.flush()
            for rec in ds_spec.get("records") or []:
                outcome, _ = await upsert_record(db, ds, dict(rec), source_url=None, update_existing=False)
                if outcome == "created":
                    report["records_added"] += 1
        await db.flush()

        overrides, dropped = _applicable(spec.get("overrides") or {})
        report["ignored_settings"] = dropped
        for team in spec.get("teams") or []:
            res = await activate_team(db, t, team, overrides=overrides, check_quota=False)
            report["teams"].append({"team": team, "agents": [a["key"] for a in res["agents"]],
                                    "workflows": [p["name"] for p in res["pipelines"]]})

        # Give the platform admin (or the given user) access to the sample workspace.
        stmt = select(User).where(User.email == admin_email) if admin_email else \
            select(User).where(User.is_platform_admin.is_(True)).order_by(User.created_at).limit(1)
        user = (await db.execute(stmt)).scalars().first()
        if user is None:
            user = (await db.execute(select(User).where(User.role == "owner").order_by(User.created_at).limit(1))).scalars().first()
        if user is not None:
            member = (await db.execute(select(Membership.id).where(Membership.user_id == user.id, Membership.tenant_id == t.id))).scalar_one_or_none()
            if member is None:
                db.add(Membership(user_id=user.id, tenant_id=t.id, role="owner", status="active"))
                report["member_added"] = user.email
        await db.commit()
    return report
