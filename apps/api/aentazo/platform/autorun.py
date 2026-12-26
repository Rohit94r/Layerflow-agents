"""Autorun: every room has ONE Autopilot workflow that runs on its own, so a client sets the room up once and never
has to press Run again. This module is the single place that knows how that works:

* the per-room, per-workspace autorun state (`tenant.settings["autorun"]`): `auto_send` (one workspace switch) and per
  room the last result summary and the failure counter. The schedule itself lives on the Autopilot pipeline
  (`enabled`, `every_minutes`, `next_run_at`), so the scheduler needs nothing new;
* activation turns the schedule ON (first run a few minutes after setup);
* the scheduler skips a room that still needs setup (no website yet), never starts a second run while one is queued,
  running or waiting for approval, and backs off after failures (retry sooner than the interval, pause after
  MAX_FAILURES with a notification);
* every finished run stores a plain result summary.
"""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from aentazo.core.db import utcnow
from aentazo.harness.registry import Team, Workflow, get_registry
from aentazo.models import Agent, Notification, Pipeline, PipelineRun, Tenant

FIRST_RUN_DELAY_MIN = 15
MIN_EVERY_MINUTES = 15
MAX_EVERY_MINUTES = 60 * 24 * 31
MAX_FAILURES = 4  # consecutive failed autoruns before the room pauses itself
RETRY_BASE_MIN = 15  # failure n retries after RETRY_BASE_MIN * 2^(n-1) minutes (never later than the normal interval)
SENDING_EFFECTS = ("crm_push", "notify", "outreach")  # what the workspace switch `auto_send` releases
INTERVAL_OPTIONS = [60, 360, 720, 1440, 10080]  # what the dashboard offers (any value in range is accepted)
FINISHED = ("succeeded", "failed", "cancelled", "awaiting_approval")


def autopilot_workflow(team: Team) -> Workflow | None:
    return next((w for w in team.workflows if w.autopilot), None)


async def autopilot_pipeline(db: AsyncSession, tenant_id: uuid.UUID, team: Team) -> Pipeline | None:
    w = autopilot_workflow(team)
    if w is None:
        return None
    return (await db.execute(select(Pipeline).where(Pipeline.tenant_id == tenant_id, Pipeline.name == w.name))).scalars().first()


def state_of(tenant: Tenant) -> dict[str, Any]:
    return dict((tenant.settings or {}).get("autorun") or {})


def auto_send_on(tenant: Tenant | None) -> bool:
    """The one workspace switch: external sends (CRM push, alerts, emails, campaigns, proposals) need no human."""
    return bool(tenant is not None and state_of(tenant).get("auto_send"))


def room_state(tenant: Tenant, team_key: str) -> dict[str, Any]:
    return dict((state_of(tenant).get("rooms") or {}).get(team_key) or {})


def save_room_state(tenant: Tenant, team_key: str, **values: Any) -> dict[str, Any]:
    settings = dict(tenant.settings or {})
    auto = dict(settings.get("autorun") or {})
    rooms = dict(auto.get("rooms") or {})
    cur = {**(rooms.get(team_key) or {}), **values}
    rooms[team_key] = cur
    auto["rooms"] = rooms
    settings["autorun"] = auto
    tenant.settings = settings
    return cur


def save_auto_send(tenant: Tenant, on: bool) -> None:
    settings = dict(tenant.settings or {})
    auto = dict(settings.get("autorun") or {})
    auto["auto_send"] = bool(on)
    settings["autorun"] = auto
    tenant.settings = settings


def switch_on(pipe: Pipeline, *, now: Any = None, delay_min: int | None = None) -> None:
    now = now or utcnow()
    pipe.enabled = True
    pipe.next_run_at = now + timedelta(minutes=FIRST_RUN_DELAY_MIN if delay_min is None else delay_min)


def clamp_interval(minutes: int) -> int:
    return max(MIN_EVERY_MINUTES, min(MAX_EVERY_MINUTES, int(minutes)))


async def needs_setup(db: AsyncSession, tenant: Tenant, team: Team) -> str | None:
    """Plain reason when the room cannot do useful work yet, else None. Autorun waits instead of failing."""
    if team.key == "seo":
        a = (await db.execute(select(Agent).where(Agent.tenant_id == tenant.id, Agent.kind == "site_crawler"))).scalars().first()
        if a is None or not str((a.config or {}).get("site_url") or "").strip():
            return "Add your website in the room settings and autorun starts."
    return None


def summarize(run: PipelineRun) -> str:
    steps = run.steps or []
    ok = [s for s in steps if s.get("status") == "succeeded"]
    failed = [s for s in steps if s.get("status") == "failed"]
    parts = [f"{len(ok)} of {len(steps)} steps done"]
    if run.content_created:
        parts.append(f"{run.content_created} content item(s) created")
    if run.items_out:
        parts.append(f"{run.items_out} result(s)")
    if failed:
        parts.append("skipped after errors: " + ", ".join(str(s.get("label") or s.get("agent_name") or s.get("name") or "step") for s in failed))
    if run.status == "awaiting_approval":
        parts.append("waiting for your approval")
    if run.status == "failed" and run.error:
        parts.append("stopped: " + run.error[:200])
    return "; ".join(parts)


def last_block(run: PipelineRun) -> dict[str, Any]:
    return {"run_id": str(run.id), "status": run.status, "trigger": run.trigger, "finished_at": run.finished_at.isoformat() if run.finished_at else None,
            "items_out": run.items_out, "content_created": run.content_created, "summary": summarize(run), "error": run.error}


async def record_result(db: AsyncSession, run_id: uuid.UUID) -> None:
    """Called when a worker finishes (or pauses) a run of a room's Autopilot: store the summary and the failure count.
    Caller commits."""
    run = await db.get(PipelineRun, run_id)
    if run is None or run.pipeline_id is None or run.status not in FINISHED:
        return
    pipe = await db.get(Pipeline, run.pipeline_id)
    tenant = await db.get(Tenant, run.tenant_id)
    if pipe is None or tenant is None:
        return
    reg = get_registry()
    team = next((t for t in reg.teams.values() if (w := autopilot_workflow(t)) is not None and w.name == pipe.name), None)
    if team is None:
        return
    cur = room_state(tenant, team.key)
    values: dict[str, Any] = {"last": last_block(run)}
    if run.status == "failed":
        values["failures"] = int(cur.get("failures") or 0) + 1
    elif run.status == "succeeded":
        values["failures"] = 0
        values["paused_reason"] = None
    if run.status == "failed" and pipe.enabled and pipe.trigger_type in ("schedule", "continuous"):
        n = await consecutive_failures(db, pipe.id)
        values["failures"] = n
        if n >= MAX_FAILURES:  # stop hammering a broken setup: pause and tell the workspace
            pipe.enabled = False
            values["paused_reason"] = f"Autorun paused after {n} failed runs in a row. Check the room, then switch autorun on again."
            db.add(Notification(tenant_id=tenant.id, kind="run_failed", title=f"Autorun paused for {team.name}",
                                body=values["paused_reason"], link=f"/teams/{team.key}"))
        else:
            pipe.next_run_at = utcnow() + timedelta(minutes=backoff_minutes(n, pipe.every_minutes or 1440))
    save_room_state(tenant, team.key, **values)


async def consecutive_failures(db: AsyncSession, pipeline_id: uuid.UUID, limit: int = MAX_FAILURES + 1) -> int:
    rows = (await db.execute(select(PipelineRun.status).where(PipelineRun.pipeline_id == pipeline_id, PipelineRun.status.in_(("succeeded", "failed")))
                             .order_by(PipelineRun.created_at.desc()).limit(limit))).scalars().all()
    n = 0
    for s in rows:
        if s != "failed":
            break
        n += 1
    return n


def backoff_minutes(failures: int, every_minutes: int) -> int:
    return min(int(every_minutes), RETRY_BASE_MIN * 2 ** max(0, failures - 1))


async def room_out(db: AsyncSession, tenant: Tenant, team: Team) -> dict[str, Any]:
    """The autorun block the dashboard shows for one room."""
    w = autopilot_workflow(team)
    pipe = await autopilot_pipeline(db, tenant.id, team)
    st = room_state(tenant, team.key)
    activated = pipe is not None
    last = st.get("last")
    if pipe is not None and not last:
        run = (await db.execute(select(PipelineRun).where(PipelineRun.pipeline_id == pipe.id, PipelineRun.status.in_(FINISHED))
                                .order_by(PipelineRun.created_at.desc()).limit(1))).scalars().first()
        last = last_block(run) if run is not None else None
    active = None
    if pipe is not None:
        active = (await db.execute(select(PipelineRun.status).where(PipelineRun.pipeline_id == pipe.id, PipelineRun.status.in_(("queued", "running", "awaiting_approval")))
                                   .order_by(PipelineRun.created_at.desc()).limit(1))).scalar_one_or_none()
    return {
        "team": team.key, "activated": activated,
        "workflow": {"key": w.key, "name": w.name, "pipeline_id": str(pipe.id) if pipe else None} if w else None,
        "enabled": bool(pipe and pipe.enabled and pipe.trigger_type in ("schedule", "continuous")),
        "every_minutes": pipe.every_minutes if pipe else (w.every_minutes if w else None),
        "next_run_at": pipe.next_run_at.isoformat() if pipe and pipe.next_run_at and pipe.enabled else None,
        "running": active, "last_run": last, "failures": int(st.get("failures") or 0), "paused_reason": st.get("paused_reason"),
        "needs_setup": await needs_setup(db, tenant, team) if activated else None,
        "auto_send": auto_send_on(tenant), "min_every_minutes": MIN_EVERY_MINUTES, "interval_options": INTERVAL_OPTIONS,
    }
