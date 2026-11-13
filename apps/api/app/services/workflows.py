"""Versioned constrained DAG validation and execution for asynchronous workflow runs."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, time, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from jsonschema import Draft202012Validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import audit
from app.core.db import session_factory, utcnow
from app.core.errors import ApiError
from app.models import ApprovalRequest, Automation, Job, Tenant, TenantWorkflow, WorkflowDefinition, WorkflowPack, WorkflowRun, WorkflowStepRun, WorkflowVersion
from app.queue import jobs as queue
from app.tools import registry as tools

MAX_STEPS = 64
MAX_WALK = 128
log = logging.getLogger("app.workflows")


def next_automation_run(automation: Automation, after: datetime) -> datetime:
    config = automation.trigger_config or {}
    if automation.trigger_type in ("interval", "poll"):
        return after + timedelta(minutes=max(1, int(config.get("interval_minutes", 60))))
    zone = ZoneInfo(automation.timezone)
    hour, minute = (int(part) for part in config.get("run_at_local", "09:00").split(":"))
    weekdays = set(config.get("weekdays", range(7))) if automation.trigger_type == "weekly" else set(range(7))
    local_after = after.astimezone(zone)
    for offset in range(0, 9):
        day = local_after.date() + timedelta(days=offset)
        if day.weekday() not in weekdays:
            continue
        local_candidate = datetime.combine(day, time(hour, minute), tzinfo=zone)
        candidate = local_candidate.astimezone(timezone.utc)
        # Skip nonexistent local times at DST transitions instead of silently
        # normalizing them to a different wall-clock time.
        if candidate.astimezone(zone).replace(tzinfo=None) != local_candidate.replace(tzinfo=None):
            continue
        if candidate > after.astimezone(timezone.utc):
            return candidate
    raise ValueError("No valid automation time found in the next nine days")


def validate_schema(schema: dict[str, Any], value: Any, *, code: str) -> None:
    errors = list(Draft202012Validator(schema or {}).iter_errors(value))
    if errors:
        raise ApiError(422, code, errors[0].message)


def validate_graph(graph: dict[str, Any]) -> list[dict[str, Any]]:
    steps = graph.get("steps")
    if not isinstance(steps, list) or not steps or len(steps) > MAX_STEPS:
        raise ApiError(422, "workflow_graph_invalid", f"Graph must have between 1 and {MAX_STEPS} steps")
    by_id: dict[str, dict[str, Any]] = {}
    for step in steps:
        if not isinstance(step, dict) or not isinstance(step.get("id"), str) or not step["id"].strip():
            raise ApiError(422, "workflow_graph_invalid", "Every step requires a non-empty id")
        if step["id"] in by_id:
            raise ApiError(422, "workflow_graph_invalid", f"Duplicate step id '{step['id']}'")
        if step.get("type") not in {"tool", "agent", "condition", "approval", "end"}:
            raise ApiError(422, "workflow_graph_invalid", f"Unsupported step type '{step.get('type')}'")
        if step["type"] == "tool" and step.get("tool") not in tools.TOOLS:
            raise ApiError(422, "workflow_graph_invalid", f"Tool '{step.get('tool')}' is not registered")
        if step["type"] == "agent" and step.get("agent") != "agent.json_transform":
            raise ApiError(422, "workflow_graph_invalid", f"Agent '{step.get('agent')}' is not registered")
        by_id[step["id"]] = step
    start = graph.get("start")
    if start not in by_id:
        raise ApiError(422, "workflow_graph_invalid", "Graph start must reference a step")
    end_nodes = {step["id"] for step in steps if step["type"] == "end"}
    if not end_nodes:
        raise ApiError(422, "workflow_graph_invalid", "Graph requires at least one end step")

    def next_ids(step: dict[str, Any]) -> list[str]:
        keys = ("next", "if_true", "if_false")
        return [step[k] for k in keys if isinstance(step.get(k), str)]

    for step in steps:
        if step["type"] == "condition" and not (step.get("if_true") and step.get("if_false")):
            raise ApiError(422, "workflow_graph_invalid", f"Condition '{step['id']}' needs if_true and if_false edges")
        if step["type"] != "end" and not next_ids(step):
            raise ApiError(422, "workflow_graph_invalid", f"Step '{step['id']}' needs a next edge")
        for nxt in next_ids(step):
            if nxt not in by_id:
                raise ApiError(422, "workflow_graph_invalid", f"Step '{step['id']}' points to unknown step '{nxt}'")

    visiting: set[str] = set()
    visited: set[str] = set()
    reached_end = False

    def visit(step_id: str) -> None:
        nonlocal reached_end
        if step_id in visiting:
            raise ApiError(422, "workflow_graph_invalid", "Workflow graph must not contain cycles")
        if step_id in visited:
            return
        visiting.add(step_id)
        step = by_id[step_id]
        reached_end = reached_end or step["type"] == "end"
        for nxt in next_ids(step):
            visit(nxt)
        visiting.remove(step_id)
        visited.add(step_id)

    visit(start)
    if not reached_end:
        raise ApiError(422, "workflow_graph_invalid", "Workflow start cannot reach an end step")
    return steps


def _path(root: dict[str, Any], path: str) -> Any:
    value: Any = root
    for key in path.split(".") if path else []:
        if isinstance(value, dict):
            value = value.get(key)
        elif isinstance(value, list) and key.isdigit() and int(key) < len(value):
            value = value[int(key)]
        else:
            return None
    return value


def resolve_refs(value: Any, *, inputs: dict[str, Any], outputs: dict[str, Any]) -> Any:
    if isinstance(value, str) and value.startswith("$input."):
        return _path(inputs, value[7:])
    if isinstance(value, str) and value.startswith("$steps."):
        path = value[7:].split(".", 1)
        return _path(outputs.get(path[0], {}), path[1] if len(path) > 1 else "")
    if isinstance(value, list):
        return [resolve_refs(v, inputs=inputs, outputs=outputs) for v in value]
    if isinstance(value, dict):
        return {k: resolve_refs(v, inputs=inputs, outputs=outputs) for k, v in value.items()}
    return value


def _condition(step: dict[str, Any], data: dict[str, Any]) -> bool:
    left = data.get("left")
    right = data.get("right")
    op = step.get("operator", "equals")
    if op == "equals":
        return left == right
    if op == "not_equals":
        return left != right
    if op == "contains":
        return isinstance(left, (str, list, dict)) and right in left
    if op == "truthy":
        return bool(left)
    if op == "greater_than":
        return isinstance(left, (int, float)) and isinstance(right, (int, float)) and left > right
    raise ApiError(422, "workflow_condition_invalid", f"Unsupported condition operator '{op}'")


async def _automation_for_run(db: AsyncSession, run: WorkflowRun) -> Automation | None:
    """Resolve the automation that spawned a run from its idempotency key.

    Scheduled/triggered runs use ``{automation.idempotency_prefix}:{stamp}`` as
    their idempotency key, so the prefix is a reliable back-reference. Manual
    runs use an unrelated key and correctly resolve to ``None``.
    """
    key = run.idempotency_key or ""
    if not key:
        return None
    prefix = key.rsplit(":", 1)[0] if ":" in key else key
    return (await db.execute(select(Automation).where(
        Automation.tenant_id == run.tenant_id,
        Automation.idempotency_prefix == prefix,
    ))).scalar_one_or_none()


async def run_workflow(run_id: uuid.UUID, tenant_id: uuid.UUID, *, provider: Any = None) -> str:
    async with session_factory()() as db:
        run = await db.get(WorkflowRun, run_id)
        if run is None or run.tenant_id != tenant_id:
            raise queue.PermanentError("Workflow run does not belong to the job workspace")
        if run.cancel_requested or run.status == "cancelled":
            run.status = "cancelled"
            run.finished_at = run.finished_at or utcnow()
            await db.commit()
            return "cancelled"
        workflow = await db.get(TenantWorkflow, run.tenant_workflow_id)
        version = await db.get(WorkflowVersion, run.workflow_version_id)
        tenant = await db.get(Tenant, tenant_id)
        if workflow is None or workflow.tenant_id != tenant_id or version is None or tenant is None:
            raise queue.PermanentError("Workflow configuration is missing or belongs to another workspace")
        if workflow.workflow_version_id != version.id and run.status == "queued":
            # A run is pinned at creation; it may continue even if the tenant publishes a newer version.
            pass
        validate_schema(version.input_schema, run.input, code="workflow_input_invalid")
        graph_steps = validate_graph(version.graph)
        by_id = {step["id"]: step for step in graph_steps}
        available = {slug for slug, spec in tools.TOOLS.items() if spec.permission_scope in (workflow.config or {}).get("allowed_scopes", ["workflow.data.read"])}
        outputs: dict[str, Any] = {}
        existing = {s.step_key: s for s in (await db.execute(select(WorkflowStepRun).where(WorkflowStepRun.run_id == run.id))).scalars()}
        run.status = "running"
        run.started_at = run.started_at or utcnow()
        await db.commit()

    cursor = version.graph["start"]
    steps_taken = 0
    current_step: str | None = None
    try:
        while cursor:
            async with session_factory()() as db:
                current = (await db.execute(select(WorkflowRun).where(
                    WorkflowRun.id == run_id, WorkflowRun.tenant_id == tenant_id,
                ))).scalar_one_or_none()
                if current is None:
                    raise queue.PermanentError("Workflow run was removed during execution")
                if current.cancel_requested or current.status == "cancelled":
                    current.status = "cancelled"
                    current.finished_at = current.finished_at or utcnow()
                    await db.commit()
                    return "cancelled"
            steps_taken += 1
            if steps_taken > MAX_WALK:
                raise queue.PermanentError("Workflow exceeded maximum step transitions")
            step = by_id[cursor]
            current_step = cursor
            kind = step["type"]
            if kind == "end":
                async with session_factory()() as db:
                    run = await db.get(WorkflowRun, run_id)
                    final_output = outputs.get(step.get("output_from"), {"steps": outputs})
                    validate_schema(version.output_schema, final_output, code="workflow_output_invalid")
                    run.output = final_output
                    run.status = "completed"
                    run.finished_at = utcnow()
                    audit(db, tenant_id=tenant_id, actor_type="workflow", actor_id=str(version.id), action="workflow.completed", entity="workflow_run", entity_id=run.id)
                    from app.services.webhooks import emit_webhook_event

                    await emit_webhook_event(db, tenant_id=tenant_id, event_type="workflow.completed",
                        event_id=str(run.id), payload={"run_id": str(run.id), "workflow_id": str(workflow.id),
                        "workflow_version_id": str(version.id), "output": final_output})
                    await dispatch_workflow_completed(db, run)
                    await db.commit()
                return "completed"
            if kind == "condition":
                data = resolve_refs(step.get("input", {}), inputs=run.input, outputs=outputs)
                decision = _condition(step, data)
                async with session_factory()() as db:
                    row = (await db.execute(select(WorkflowStepRun).where(
                        WorkflowStepRun.run_id == run_id, WorkflowStepRun.step_key == cursor,
                    ))).scalar_one_or_none()
                    if row is None:
                        row = WorkflowStepRun(run_id=run_id, step_key=cursor, step_type="condition", input=data)
                        db.add(row)
                    row.status = "completed"
                    row.input = data
                    row.output = {"result": decision}
                    row.started_at = row.started_at or utcnow()
                    row.finished_at = utcnow()
                    outputs[cursor] = row.output
                    await db.commit()
                cursor = step["if_true"] if decision else step["if_false"]
                continue
            async with session_factory()() as db:
                row = existing.get(cursor)
                if row is None:
                    row = WorkflowStepRun(run_id=run_id, step_key=cursor, step_type=kind, status="running", input={})
                    db.add(row)
                    await db.flush()
                    existing[cursor] = row
                if row.status == "completed":
                    outputs[cursor] = row.output
                    cursor = step.get("next")
                    continue
                if kind == "approval" or (kind == "tool" and tools.TOOLS[step["tool"]].approval_required):
                    if row.status != "approved":
                        row.status = "waiting_approval"
                        request = (await db.execute(select(ApprovalRequest).where(
                            ApprovalRequest.run_id == run_id, ApprovalRequest.step_key == cursor,
                            ApprovalRequest.status == "pending",
                        ))).scalar_one_or_none()
                        if request is None:
                            db.add(ApprovalRequest(
                                tenant_id=tenant_id, run_id=run_id, step_key=cursor,
                                requested_action={"type": kind, "tool": step.get("tool"), "input": step.get("input", {})},
                            ))
                        run = await db.get(WorkflowRun, run_id)
                        run.status = "waiting_approval"
                        from app.services.webhooks import emit_webhook_event

                        await emit_webhook_event(db, tenant_id=tenant_id, event_type="workflow.approval_requested",
                            event_id=f"{run.id}:{cursor}", payload={"run_id": str(run.id), "step_key": cursor})
                        await db.commit()
                        return "waiting_approval"
                if kind == "approval":
                    row.status = "completed"
                    row.output = {"approved": True}
                    row.finished_at = utcnow()
                    outputs[cursor] = row.output
                    await db.commit()
                    cursor = step.get("next")
                    continue
                row.input = resolve_refs(step.get("input", {}), inputs=run.input, outputs=outputs)
                row.attempts += 1
                row.started_at = row.started_at or utcnow()
                await db.commit()
                input_data = row.input

            if kind == "tool":
                tool_ctx = type("ToolContext", (), {
                    "tool_allowlist": available, "tenant_id": tenant_id, "tenant": tenant,
                    "provider": provider, "run_id": run_id, "step_key": cursor,
                    "idempotency_key": f"workflow:{run_id}:{cursor}",
                })()
                output = await tools.execute(step["tool"], input_data, tool_ctx)
            elif kind == "agent":
                from app.agents.runtime import execute_agent

                output = await execute_agent(step["agent"], input_data, provider=provider, tenant_id=tenant_id)
            else:
                raise queue.PermanentError(f"Unsupported workflow step type '{kind}'")
            async with session_factory()() as db:
                row = (await db.execute(select(WorkflowStepRun).where(WorkflowStepRun.run_id == run_id, WorkflowStepRun.step_key == cursor))).scalar_one()
                row.status = "completed"
                row.output = output
                row.finished_at = utcnow()
                outputs[cursor] = output
                await db.commit()
            cursor = step.get("next")
        raise queue.PermanentError("Workflow stopped without an end step")
    except Exception as exc:
        async with session_factory()() as db:
            row = await db.get(WorkflowRun, run_id)
            if row is not None:
                job = await db.get(Job, row.job_id) if row.job_id else None
                retryable = getattr(exc, "retryable", True)
                will_retry = bool(retryable and job is not None and job.attempts < job.max_attempts)
                row.status = "retrying" if will_retry else "failed"
                row.error = f"{exc.__class__.__name__}: {str(exc)[:1000]}"
                row.finished_at = None if will_retry else utcnow()
                if current_step:
                    step_row = (await db.execute(select(WorkflowStepRun).where(
                        WorkflowStepRun.run_id == run_id, WorkflowStepRun.step_key == current_step,
                    ))).scalar_one_or_none()
                    if step_row is not None and step_row.status != "completed":
                        step_row.status = "retrying" if will_retry else "failed"
                        step_row.error = row.error
                        if not will_retry:
                            step_row.finished_at = utcnow()
                if not will_retry:
                    from app.services.webhooks import emit_webhook_event

                    await emit_webhook_event(db, tenant_id=tenant_id, event_type="workflow.failed",
                        event_id=str(row.id), payload={"run_id": str(row.id), "error": row.error})
                    automation = await _automation_for_run(db, row)
                    if automation is not None:
                        await emit_webhook_event(db, tenant_id=tenant_id, event_type="automation.failed",
                            event_id=f"{automation.id}:{row.id}",
                            payload={"automation_id": str(automation.id), "run_id": str(row.id), "error": row.error})
                        if (automation.trigger_config or {}).get("failure_notify"):
                            from app.services import alerts

                            await alerts.send(
                                "automation_failed",
                                f"Automation {automation.name} failed: {row.error[:300]}",
                            )
                await db.commit()
        raise


async def _create_triggered_run(
    db: AsyncSession, automation: Automation, tenant: Tenant, workflow: TenantWorkflow, *,
    input_data: dict[str, Any], event_key: str, trigger_type: str,
) -> WorkflowRun | None:
    """Create one run for an event/record automation, respecting its rate limits."""
    from app.services.workflow_runs import create_workflow_run

    now = utcnow()
    prefix = f"{automation.idempotency_prefix}:"
    recent_runs = int(await db.scalar(select(func.count()).select_from(WorkflowRun).where(
        WorkflowRun.tenant_id == tenant.id, WorkflowRun.idempotency_key.like(f"{prefix}%"),
        WorkflowRun.created_at >= now - timedelta(days=1),
    )) or 0)
    if recent_runs >= automation.max_runs_per_day:
        return None
    active = int(await db.scalar(select(func.count()).select_from(WorkflowRun).where(
        WorkflowRun.tenant_id == tenant.id, WorkflowRun.idempotency_key.like(f"{prefix}%"),
        WorkflowRun.status.in_(("queued", "running", "retrying", "waiting_approval")),
    )) or 0)
    if active >= max(1, automation.concurrency_limit):
        return None
    try:
        run, deduplicated = await create_workflow_run(
            db, tenant=tenant, workflow=workflow, input_data=input_data,
            idempotency_key=f"{automation.idempotency_prefix}:{event_key}",
            trigger_type=trigger_type, version_id=automation.workflow_version_id,
            actor_type="automation", actor_id=str(automation.id), source=trigger_type,
        )
    except ApiError as exc:
        log.info("automation %s skipped event %s: %s", automation.id, event_key, exc.message)
        return None
    if not deduplicated:
        automation.last_run_at = now
    return run


async def dispatch_record_change(
    db: AsyncSession, *, tenant_id: uuid.UUID, record_type: str, action: str,
    record: dict[str, Any],
) -> int:
    """Fire matching record-created/updated automations for a tenant-owned record."""
    tenant = await db.get(Tenant, tenant_id)
    if tenant is None or tenant.status != "active":
        return 0
    rows = (await db.execute(select(Automation).where(
        Automation.tenant_id == tenant_id, Automation.enabled.is_(True),
        Automation.trigger_type == "record_change",
    ))).scalars().all()
    dispatched = 0
    for automation in rows:
        config = automation.trigger_config or {}
        if config.get("record_type") not in (None, record_type):
            continue
        actions = config.get("actions") or ["created", "updated"]
        if action not in actions:
            continue
        workflow = await db.get(TenantWorkflow, automation.tenant_workflow_id)
        if workflow is None or not workflow.enabled:
            continue
        event_key = str(record.get("id") or uuid.uuid4().hex)
        inputs = {**automation.inputs, "record": record, "change": {"record_type": record_type, "action": action}}
        run = await _create_triggered_run(
            db, automation, tenant, workflow, input_data=inputs,
            event_key=f"{record_type}:{action}:{event_key}", trigger_type="record_change",
        )
        if run is not None:
            dispatched += 1
    return dispatched


async def dispatch_workflow_completed(db: AsyncSession, run: WorkflowRun) -> int:
    """Fire upstream-workflow-completion automations after a run succeeds."""
    tenant = await db.get(Tenant, run.tenant_id)
    if tenant is None or tenant.status != "active":
        return 0
    rows = (await db.execute(select(Automation).where(
        Automation.tenant_id == run.tenant_id, Automation.enabled.is_(True),
        Automation.trigger_type == "workflow_completed",
    ))).scalars().all()
    dispatched = 0
    for automation in rows:
        config = automation.trigger_config or {}
        source_id = config.get("source_workflow_id")
        if source_id and str(source_id) != str(run.tenant_workflow_id):
            continue
        if not config.get("allow_self") and automation.tenant_workflow_id == run.tenant_workflow_id:
            continue
        workflow = await db.get(TenantWorkflow, automation.tenant_workflow_id)
        if workflow is None or not workflow.enabled:
            continue
        inputs = {**automation.inputs, "workflow_run": {
            "id": str(run.id), "status": run.status, "output": run.output or {},
            "workflow_id": str(run.tenant_workflow_id),
        }}
        created = await _create_triggered_run(
            db, automation, tenant, workflow, input_data=inputs,
            event_key=f"completed:{run.id}", trigger_type="workflow_completed",
        )
        if created is not None:
            dispatched += 1
    return dispatched


async def dispatch_automations(db: AsyncSession) -> int:
    now = utcnow()
    due = (await db.execute(select(Automation).where(
        Automation.enabled.is_(True), Automation.trigger_type.in_(("interval", "daily", "weekly", "poll")), Automation.next_run_at <= now,
    ).order_by(Automation.next_run_at).limit(100))).scalars().all()
    dispatched = 0
    for automation in due:
        tenant = await db.get(Tenant, automation.tenant_id)
        workflow = await db.get(TenantWorkflow, automation.tenant_workflow_id)
        if tenant is None or tenant.status != "active" or workflow is None or not workflow.enabled:
            automation.enabled = False
            continue
        stamp = automation.next_run_at.isoformat() if automation.next_run_at else now.isoformat()
        run = await _create_triggered_run(
            db, automation, tenant, workflow, input_data=automation.inputs,
            event_key=stamp, trigger_type="schedule",
        )
        if run is not None:
            dispatched += 1
        automation.next_run_at = next_automation_run(automation, now)
    if due:
        await db.commit()
    return dispatched
