"""Scheduled work: the worker's scheduler tick starts every enabled `schedule` pipeline and every active agent
with a schedule whose `next_run_at` has passed. Something that still has a queued/running run is not started
again (no pile-up when a run outlasts its interval); its next slot simply moves on. Paused agents are skipped.
A workspace over its quota (or suspended) gets a notification instead of a run.

`continuous` pipelines (autopilot) run again `every_minutes` after the previous run ENDS: while a run is busy the next
slot keeps moving forward, so the cooldown counts from the finish. They pause on their own while
`CONTINUOUS_MAX_WAITING` runs wait for approval, so an unattended room never buries the reviewer."""

from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from aentazo.core.db import utcnow
from aentazo.core.errors import ApiError
from aentazo.models import Agent, Notification, Pipeline, PipelineRun
from aentazo.harness.registry import get_registry
from aentazo.models import Tenant
from aentazo.platform.autorun import autopilot_workflow, needs_setup
from aentazo.platform.runtime import start_run

CONTINUOUS_MAX_WAITING = 3


def autopilot_names() -> set[str]:
    return {w.name for t in get_registry().teams.values() if (w := autopilot_workflow(t)) is not None}


async def _busy(db: AsyncSession, **where: uuid.UUID) -> bool:
    stmt = select(PipelineRun.id).where(PipelineRun.status.in_(("queued", "running")))
    for k, v in where.items():
        stmt = stmt.where(getattr(PipelineRun, k) == v)
    return (await db.execute(stmt.limit(1))).scalar_one_or_none() is not None


async def _waiting(db: AsyncSession, pipeline_id: uuid.UUID) -> int:
    from sqlalchemy import func

    return int((await db.execute(select(func.count(PipelineRun.id)).where(
        PipelineRun.pipeline_id == pipeline_id, PipelineRun.status == "awaiting_approval"))).scalar_one())


async def tick_pipelines(db: AsyncSession) -> int:
    now = utcnow()
    started = 0
    due = (await db.execute(select(Pipeline).where(
        Pipeline.trigger_type.in_(("schedule", "continuous")), Pipeline.enabled.is_(True), Pipeline.next_run_at.is_not(None),
        Pipeline.next_run_at <= now
    ))).scalars().all()
    agents = (await db.execute(select(Agent).where(
        Agent.status == "active", Agent.every_minutes.is_not(None), Agent.next_run_at.is_not(None), Agent.next_run_at <= now
    ))).scalars().all()
    targets: list[Pipeline | Agent] = [*due, *agents]
    for target in targets:
        target.next_run_at = now + timedelta(minutes=max(5, int(target.every_minutes or 60)))
        is_pipe = isinstance(target, Pipeline)
        if await _busy(db, **({"pipeline_id": target.id} if is_pipe else {"agent_id": target.id})):
            continue
        if is_pipe and target.name in autopilot_names():
            # A room's Autopilot: one parent run at a time (a run waiting for a human counts), and a room that still
            # needs setup waits instead of failing.
            if await _waiting(db, target.id) >= CONTINUOUS_MAX_WAITING:
                continue
            tenant = await db.get(Tenant, target.tenant_id)
            team = next(t for t in get_registry().teams.values() if (w := autopilot_workflow(t)) is not None and w.name == target.name)
            if tenant is not None and await needs_setup(db, tenant, team):
                target.next_run_at = now + timedelta(minutes=15)  # look again soon: the run starts once the website is set
                continue
        if is_pipe and target.trigger_type == "continuous" and await _waiting(db, target.id) >= CONTINUOUS_MAX_WAITING:
            continue
        try:
            if is_pipe:
                await start_run(db, target, trigger="schedule")
            else:
                await start_run(db, agent=target, trigger="schedule")
            started += 1
        except ApiError as exc:  # quota exceeded / workspace suspended: tell the workspace, skip this slot
            db.add(Notification(tenant_id=target.tenant_id, kind="quota", title=f"Scheduled run of {target.name} skipped",
                                body=exc.message, link="/usage"))
    # Autopilot cooldown counts from the end of the run: push the slot of every busy continuous pipeline forward.
    busy_cont = (await db.execute(select(Pipeline).where(
        Pipeline.trigger_type == "continuous", Pipeline.enabled.is_(True),
        Pipeline.id.in_(select(PipelineRun.pipeline_id).where(PipelineRun.status.in_(("queued", "running"))))
    ))).scalars().all()
    for p in busy_cont:
        p.next_run_at = max(p.next_run_at or now, now + timedelta(minutes=max(5, int(p.every_minutes or 30))))
    if due or agents or busy_cont:
        await db.commit()
    return started
