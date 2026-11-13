"""Tenant-scoped workflow packs, workflow versions, asynchronous runs and approvals."""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import uuid
from datetime import timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import audit
from app.core.db import utcnow
from app.core.deps import ROLE_ADMIN, ROLE_REVIEW, Principal, client_ip, current_principal, get_db, require, require_scope
from app.core.errors import ApiError, conflict, not_found
from app.core.security import constant_time_equals, decrypt_secret, encrypt_secret
from app.models import (
    AgentDefinition, AgentVersion, ApprovalRequest, Automation, Tenant, TenantAgent,
    TenantPackInstallation, TenantWorkflow, ToolDefinition, WorkflowDefinition,
    WorkflowPack, WorkflowRun, WorkflowStepRun, WorkflowVersion,
)
from app.packs.catalog import PACKS
from app.queue import jobs as queue
from app.schemas import AgentInstanceIn, ApprovalDecisionIn, AutomationCreateIn, WorkflowCreateIn, WorkflowRunIn, WorkflowValidateIn
from app.services.workflows import next_automation_run, validate_graph, validate_schema
from app.services.rate_limits import hit_shared
from app.tools.registry import TOOLS

router = APIRouter(tags=["workflows"])


async def ensure_catalog(db: AsyncSession) -> None:
    pack_rows: dict[str, WorkflowPack] = {}
    for slug, pack in PACKS.items():
        row = (await db.execute(select(WorkflowPack).where(WorkflowPack.slug == slug, WorkflowPack.version == pack["version"]))).scalar_one_or_none()
        if row is None:
            row = WorkflowPack(slug=slug, version=pack["version"], name=pack["name"], manifest=pack)
            db.add(row)
            await db.flush()
        pack_rows[slug] = row
        for template in pack["workflows"]:
            definition = (await db.execute(select(WorkflowDefinition).where(
                WorkflowDefinition.tenant_id.is_(None), WorkflowDefinition.slug == template["slug"],
            ))).scalar_one_or_none()
            if definition is None:
                definition = WorkflowDefinition(tenant_id=None, pack_id=row.id, slug=template["slug"], name=template["name"])
                db.add(definition)
                await db.flush()
            version = (await db.execute(select(WorkflowVersion).where(
                WorkflowVersion.workflow_id == definition.id, WorkflowVersion.version == 1,
            ))).scalar_one_or_none()
            if version is None:
                version = WorkflowVersion(
                    workflow_id=definition.id, version=1, input_schema=template["input_schema"],
                    output_schema=template["output_schema"], graph=template["graph"], lifecycle="published",
                )
                db.add(version)
    for slug, spec in TOOLS.items():
        row = (await db.execute(select(ToolDefinition).where(ToolDefinition.slug == slug))).scalar_one_or_none()
        if row is None:
            db.add(ToolDefinition(
                slug=slug, name=spec.name, description=spec.description, input_schema=spec.input_schema,
                output_schema=spec.output_schema, permission_scope=spec.permission_scope,
                side_effect=spec.side_effect, approval_required=spec.approval_required,
                timeout_seconds=spec.timeout_seconds, enabled=True,
            ))
    # Agent definition metadata is code-backed; no tenant-supplied handler can execute.
    definition = (await db.execute(select(AgentDefinition).where(AgentDefinition.slug == "agent.json_transform"))).scalar_one_or_none()
    if definition is None:
        definition = AgentDefinition(slug="agent.json_transform", name="JSON transform", description="Schema constrained model transformation")
        db.add(definition)
        await db.flush()
        db.add(AgentVersion(
            agent_id=definition.id, version="1.0.0", handler="agent.json_transform",
            input_schema={"type": "object", "required": ["instruction", "data"]},
            output_schema={"type": "object"}, allowed_tools=[], execution_type="model",
            timeout_seconds=180, retry_limit=2, token_limit=4096, lifecycle="active",
        ))
    await db.commit()


def _run_out(run: WorkflowRun) -> dict:
    return {
        "id": str(run.id), "tenant_workflow_id": str(run.tenant_workflow_id),
        "workflow_version_id": str(run.workflow_version_id), "status": run.status,
        "cancel_requested": run.cancel_requested,
        "trigger_type": run.trigger_type, "input": run.input, "output": run.output,
        "error": run.error, "created_at": run.created_at.isoformat(),
        "started_at": run.started_at.isoformat() if run.started_at else None,
        "finished_at": run.finished_at.isoformat() if run.finished_at else None,
    }


@router.get("/tools")
async def list_tools(principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    await ensure_catalog(db)
    rows = (await db.execute(select(ToolDefinition).where(ToolDefinition.enabled.is_(True)).order_by(ToolDefinition.slug))).scalars()
    return {"items": [{"slug": r.slug, "name": r.name, "description": r.description,
                      "input_schema": r.input_schema, "output_schema": r.output_schema,
                      "permission_scope": r.permission_scope, "side_effect": r.side_effect,
                      "approval_required": r.approval_required, "timeout_seconds": r.timeout_seconds} for r in rows]}


@router.get("/agents")
async def list_agent_definitions(principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    await ensure_catalog(db)
    rows = (await db.execute(select(AgentDefinition).order_by(AgentDefinition.slug))).scalars().all()
    result = []
    for row in rows:
        versions = (await db.execute(select(AgentVersion).where(AgentVersion.agent_id == row.id).order_by(AgentVersion.created_at.desc()))).scalars().all()
        instance = (await db.execute(select(TenantAgent).where(
            TenantAgent.tenant_id == principal.tenant_id, TenantAgent.agent_id == row.id,
        ))).scalar_one_or_none()
        result.append({"id": str(row.id), "slug": row.slug, "name": row.name, "description": row.description,
                       "lifecycle": row.lifecycle, "enabled": bool(instance and instance.enabled),
                       "tenant_agent_id": str(instance.id) if instance else None,
                       "config": instance.config if instance else {}, "versions": [{"id": str(v.id), "version": v.version,
                       "input_schema": v.input_schema, "output_schema": v.output_schema, "model_policy": v.model_policy,
                       "allowed_tools": v.allowed_tools, "execution_type": v.execution_type,
                       "timeout_seconds": v.timeout_seconds, "retry_limit": v.retry_limit,
                       "token_limit": v.token_limit, "approval_required": v.approval_required,
                       "lifecycle": v.lifecycle} for v in versions]})
    return {"items": result}


@router.post("/agents/{slug}/enable")
async def enable_agent(slug: str, body: AgentInstanceIn, principal: Principal = Depends(require(ROLE_ADMIN)), db: AsyncSession = Depends(get_db)):
    await ensure_catalog(db)
    definition = (await db.execute(select(AgentDefinition).where(AgentDefinition.slug == slug, AgentDefinition.lifecycle == "active"))).scalar_one_or_none()
    if definition is None:
        raise not_found("agent definition")
    query = select(AgentVersion).where(AgentVersion.agent_id == definition.id, AgentVersion.lifecycle == "active")
    if body.version:
        query = query.where(AgentVersion.version == body.version)
    version = (await db.execute(query.order_by(AgentVersion.created_at.desc()))).scalars().first()
    if version is None:
        raise not_found("active agent version")
    instance = (await db.execute(select(TenantAgent).where(
        TenantAgent.tenant_id == principal.tenant_id, TenantAgent.agent_id == definition.id,
    ))).scalar_one_or_none()
    if instance is None:
        instance = TenantAgent(tenant_id=principal.tenant_id, agent_id=definition.id, version_id=version.id, config=body.config, enabled=True)
        db.add(instance)
    else:
        instance.version_id = version.id
        instance.config = body.config
        instance.enabled = True
    audit(db, tenant_id=principal.tenant_id, actor_type="user", actor_id=principal.user.id,
          action="agent.enable", entity="tenant_agent", entity_id=instance.id, detail={"slug": slug, "version": version.version})
    await db.commit()
    return {"id": str(instance.id), "slug": slug, "version": version.version, "enabled": True, "config": instance.config}


@router.post("/agents/{slug}/disable")
async def disable_agent(slug: str, principal: Principal = Depends(require(ROLE_ADMIN)), db: AsyncSession = Depends(get_db)):
    instance = (await db.execute(select(TenantAgent).join(AgentDefinition, AgentDefinition.id == TenantAgent.agent_id)
        .where(TenantAgent.tenant_id == principal.tenant_id, AgentDefinition.slug == slug))).scalar_one_or_none()
    if instance is None:
        raise not_found("tenant agent")
    instance.enabled = False
    audit(db, tenant_id=principal.tenant_id, actor_type="user", actor_id=principal.user.id,
          action="agent.disable", entity="tenant_agent", entity_id=instance.id, detail={"slug": slug})
    await db.commit()
    return {"id": str(instance.id), "enabled": False}


@router.get("/workflow-packs")
async def list_packs(principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    await ensure_catalog(db)
    installs = set((await db.execute(select(TenantPackInstallation.pack_id).where(
        TenantPackInstallation.tenant_id == principal.tenant_id, TenantPackInstallation.enabled.is_(True),
    ))).scalars())
    rows = (await db.execute(select(WorkflowPack).where(WorkflowPack.enabled.is_(True)).order_by(WorkflowPack.name))).scalars()
    return {"items": [{"id": str(r.id), "slug": r.slug, "version": r.version, "name": r.name,
                       "manifest": r.manifest, "installed": r.id in installs} for r in rows]}


@router.post("/workflow-packs/{slug}/install", status_code=201)
async def install_pack(slug: str, principal: Principal = Depends(require(ROLE_ADMIN)), db: AsyncSession = Depends(get_db)):
    await ensure_catalog(db)
    pack = (await db.execute(select(WorkflowPack).where(WorkflowPack.slug == slug, WorkflowPack.enabled.is_(True)))).scalar_one_or_none()
    if pack is None:
        raise not_found("workflow pack")
    installation = (await db.execute(select(TenantPackInstallation).where(
        TenantPackInstallation.tenant_id == principal.tenant_id, TenantPackInstallation.pack_id == pack.id,
    ))).scalar_one_or_none()
    if installation is None:
        installation = TenantPackInstallation(tenant_id=principal.tenant_id, pack_id=pack.id, config={}, enabled=True)
        db.add(installation)
        for template in pack.manifest.get("workflows", []):
            definition = (await db.execute(select(WorkflowDefinition).where(
                WorkflowDefinition.tenant_id.is_(None), WorkflowDefinition.slug == template["slug"],
            ))).scalar_one()
            version = (await db.execute(select(WorkflowVersion).where(
                WorkflowVersion.workflow_id == definition.id, WorkflowVersion.version == 1,
            ))).scalar_one()
            current = (await db.execute(select(TenantWorkflow).where(
                TenantWorkflow.tenant_id == principal.tenant_id, TenantWorkflow.workflow_version_id == version.id,
            ))).scalar_one_or_none()
            if current is None:
                db.add(TenantWorkflow(
                    tenant_id=principal.tenant_id, workflow_version_id=version.id,
                    name=template["name"], config={"allowed_scopes": pack.manifest.get("allowed_scopes", [])}, enabled=True,
                ))
    installation.enabled = True
    audit(db, tenant_id=principal.tenant_id, actor_type="user", actor_id=principal.user.id,
          action="workflow_pack.install", entity="workflow_pack", entity_id=pack.id, detail={"slug": slug})
    await db.commit()
    return {"ok": True, "pack": slug}


@router.get("/workflows")
async def list_workflows(principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(TenantWorkflow, WorkflowVersion, WorkflowDefinition)
        .join(WorkflowVersion, WorkflowVersion.id == TenantWorkflow.workflow_version_id)
        .join(WorkflowDefinition, WorkflowDefinition.id == WorkflowVersion.workflow_id)
        .where(TenantWorkflow.tenant_id == principal.tenant_id).order_by(TenantWorkflow.created_at.desc()))).all()
    return {"items": [{"id": str(w.id), "name": w.name, "enabled": w.enabled,
                       "workflow_id": str(d.id), "slug": d.slug, "version_id": str(v.id), "version": v.version,
                       "description": d.description,
                       "input_schema": v.input_schema, "output_schema": v.output_schema, "graph": v.graph,
                       "config": w.config} for w, v, d in rows]}


@router.post("/workflows/validate")
async def validate_workflow(body: WorkflowValidateIn, principal: Principal = Depends(require(ROLE_ADMIN))):
    """Validate a graph and optional schemas without publishing a version."""
    steps = validate_graph(body.graph)
    try:
        from jsonschema import Draft202012Validator

        Draft202012Validator.check_schema(body.input_schema)
        Draft202012Validator.check_schema(body.output_schema)
    except Exception as exc:
        raise ApiError(422, "workflow_schema_invalid", str(exc)[:500]) from exc
    return {
        "ok": True,
        "step_count": len(steps),
        "steps": [{"id": step["id"], "type": step["type"]} for step in steps],
    }


@router.post("/workflows", status_code=201)
async def create_workflow(body: WorkflowCreateIn, principal: Principal = Depends(require(ROLE_ADMIN)), db: AsyncSession = Depends(get_db)):
    validate_graph(body.graph)
    try:
        from jsonschema import Draft202012Validator
        Draft202012Validator.check_schema(body.input_schema)
        Draft202012Validator.check_schema(body.output_schema)
    except Exception as exc:
        raise ApiError(422, "workflow_schema_invalid", str(exc)[:500]) from exc
    exists = (await db.execute(select(WorkflowDefinition.id).where(
        WorkflowDefinition.tenant_id == principal.tenant_id, WorkflowDefinition.slug == body.slug,
    ))).scalar_one_or_none()
    if exists:
        raise conflict("workflow_exists", "Workflow slug already exists in this workspace")
    definition = WorkflowDefinition(tenant_id=principal.tenant_id, slug=body.slug, name=body.name, description=body.description)
    db.add(definition)
    await db.flush()
    version = WorkflowVersion(
        workflow_id=definition.id, version=1, input_schema=body.input_schema,
        output_schema=body.output_schema, graph=body.graph, lifecycle="published", created_by=principal.user.id,
    )
    db.add(version)
    await db.flush()
    workflow = TenantWorkflow(
        tenant_id=principal.tenant_id, workflow_version_id=version.id, name=body.name,
        config={"allowed_scopes": body.allowed_scopes}, enabled=True,
    )
    db.add(workflow)
    audit(db, tenant_id=principal.tenant_id, actor_type="user", actor_id=principal.user.id,
          action="workflow.create", entity="workflow", entity_id=definition.id, detail={"slug": body.slug})
    await db.commit()
    return {"id": str(workflow.id), "workflow_id": str(definition.id), "version_id": str(version.id), "version": version.version}


@router.put("/workflows/{workflow_id}")
async def publish_workflow_version(workflow_id: str, body: WorkflowCreateIn,
                                   principal: Principal = Depends(require(ROLE_ADMIN)), db: AsyncSession = Depends(get_db)):
    try:
        wid = uuid.UUID(workflow_id)
    except ValueError as exc:
        raise not_found("workflow") from exc
    validate_graph(body.graph)
    try:
        from jsonschema import Draft202012Validator
        Draft202012Validator.check_schema(body.input_schema)
        Draft202012Validator.check_schema(body.output_schema)
    except Exception as exc:
        raise ApiError(422, "workflow_schema_invalid", str(exc)[:500]) from exc
    definition = (await db.execute(select(WorkflowDefinition).where(
        WorkflowDefinition.id == wid, WorkflowDefinition.tenant_id == principal.tenant_id,
    ))).scalar_one_or_none()
    if definition is None:
        raise not_found("workflow")
    workflow = (await db.execute(select(TenantWorkflow).join(WorkflowVersion, WorkflowVersion.id == TenantWorkflow.workflow_version_id)
        .where(TenantWorkflow.tenant_id == principal.tenant_id, WorkflowVersion.workflow_id == definition.id))).scalars().first()
    if workflow is None:
        raise not_found("tenant workflow")
    if body.slug != definition.slug:
        raise conflict("workflow_slug_immutable", "Workflow slug cannot be changed after creation")
    latest = await db.scalar(select(func.max(WorkflowVersion.version)).where(WorkflowVersion.workflow_id == definition.id))
    version = WorkflowVersion(
        workflow_id=definition.id, version=int(latest or 0) + 1, input_schema=body.input_schema,
        output_schema=body.output_schema, graph=body.graph, lifecycle="published", created_by=principal.user.id,
    )
    db.add(version)
    await db.flush()
    definition.name = body.name
    definition.description = body.description
    workflow.workflow_version_id = version.id
    workflow.name = body.name
    workflow.config = {**workflow.config, "allowed_scopes": body.allowed_scopes}
    audit(db, tenant_id=principal.tenant_id, actor_type="user", actor_id=principal.user.id,
          action="workflow.version.publish", entity="workflow_version", entity_id=version.id,
          detail={"workflow_id": str(definition.id), "version": version.version})
    await db.commit()
    return {"workflow_id": str(definition.id), "tenant_workflow_id": str(workflow.id),
            "version_id": str(version.id), "version": version.version}


@router.post("/workflows/{workflow_id}/runs", status_code=202)
async def start_workflow(workflow_id: str, body: WorkflowRunIn, principal: Principal = Depends(require_scope("workflow.run", ROLE_REVIEW)), db: AsyncSession = Depends(get_db)):
    try:
        wid = uuid.UUID(workflow_id)
    except ValueError as exc:
        raise not_found("workflow") from exc
    workflow = (await db.execute(select(TenantWorkflow).where(
        TenantWorkflow.id == wid, TenantWorkflow.tenant_id == principal.tenant_id, TenantWorkflow.enabled.is_(True),
    ))).scalar_one_or_none()
    if workflow is None:
        raise not_found("workflow")
    from app.services.workflow_runs import create_workflow_run

    run, deduplicated = await create_workflow_run(
        db, tenant=principal.tenant, workflow=workflow, input_data=body.input,
        idempotency_key=body.idempotency_key, trigger_type="manual",
        actor_type="user", actor_id=principal.user.id,
    )
    await db.commit()
    return {"run": _run_out(run), "deduplicated": deduplicated}


@router.get("/runs")
async def list_runs(principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(WorkflowRun).where(WorkflowRun.tenant_id == principal.tenant_id)
                             .order_by(WorkflowRun.created_at.desc()).limit(100))).scalars()
    return {"items": [_run_out(r) for r in rows]}


@router.get("/runs/{run_id}")
async def get_run(run_id: str, principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    try:
        rid = uuid.UUID(run_id)
    except ValueError as exc:
        raise not_found("workflow run") from exc
    run = (await db.execute(select(WorkflowRun).where(WorkflowRun.id == rid, WorkflowRun.tenant_id == principal.tenant_id))).scalar_one_or_none()
    if run is None:
        raise not_found("workflow run")
    steps = (await db.execute(select(WorkflowStepRun).where(WorkflowStepRun.run_id == run.id).order_by(WorkflowStepRun.started_at))).scalars()
    approvals = (await db.execute(select(ApprovalRequest).where(ApprovalRequest.run_id == run.id))).scalars()
    return {"run": _run_out(run), "steps": [{"step_key": s.step_key, "step_type": s.step_type,
            "status": s.status, "input": s.input, "output": s.output, "error": s.error,
            "attempts": s.attempts} for s in steps],
            "approvals": [{"id": str(a.id), "step_key": a.step_key, "status": a.status,
            "requested_action": a.requested_action, "decision_note": a.decision_note} for a in approvals]}


@router.post("/runs/{run_id}/cancel")
async def cancel_run(run_id: str, principal: Principal = Depends(require(ROLE_ADMIN)), db: AsyncSession = Depends(get_db)):
    try:
        rid = uuid.UUID(run_id)
    except ValueError as exc:
        raise not_found("workflow run") from exc
    run = (await db.execute(select(WorkflowRun).where(
        WorkflowRun.id == rid, WorkflowRun.tenant_id == principal.tenant_id,
    ))).scalar_one_or_none()
    if run is None:
        raise not_found("workflow run")
    if run.status in {"completed", "failed", "rejected", "cancelled"}:
        raise conflict("workflow_run_terminal", "A completed workflow run cannot be cancelled")
    run.cancel_requested = True
    if run.status == "queued":
        run.status = "cancelled"
        run.finished_at = utcnow()
    audit(db, tenant_id=principal.tenant_id, actor_type="user", actor_id=principal.user.id,
          action="workflow.cancel", entity="workflow_run", entity_id=run.id)
    await db.commit()
    return {"run": _run_out(run), "cancellation_requested": run.status != "cancelled"}


@router.post("/runs/{run_id}/approvals/{approval_id}")
async def decide_approval(run_id: str, approval_id: str, body: ApprovalDecisionIn,
                          principal: Principal = Depends(require_scope("workflow.approve", ROLE_REVIEW)), db: AsyncSession = Depends(get_db)):
    try:
        rid, aid = uuid.UUID(run_id), uuid.UUID(approval_id)
    except ValueError as exc:
        raise not_found("approval") from exc
    approval = (await db.execute(select(ApprovalRequest).where(
        ApprovalRequest.id == aid, ApprovalRequest.run_id == rid, ApprovalRequest.tenant_id == principal.tenant_id,
        ApprovalRequest.status == "pending",
    ))).scalar_one_or_none()
    run = await db.get(WorkflowRun, rid)
    if approval is None or run is None or run.tenant_id != principal.tenant_id:
        raise not_found("approval")
    approval.status = "approved" if body.decision == "approve" else "rejected"
    approval.decided_by = principal.user.id
    approval.decision_note = body.note
    approval.decided_at = utcnow()
    step = (await db.execute(select(WorkflowStepRun).where(
        WorkflowStepRun.run_id == rid, WorkflowStepRun.step_key == approval.step_key,
    ))).scalar_one_or_none()
    if body.decision == "approve":
        if step is not None:
            step.status = "approved"
        run.status = "queued"
        job = await queue.enqueue(db, tenant_id=principal.tenant_id, type="workflow_run",
                                  payload={"run_id": str(run.id)}, dedupe_key=f"workflow-resume:{run.id}:{approval.id}", created_by=principal.user.id)
        run.job_id = job.id
    else:
        run.status = "rejected"
        run.error = body.note or "Approval rejected"
        run.finished_at = utcnow()
    audit(db, tenant_id=principal.tenant_id, actor_type="user", actor_id=principal.user.id,
          action=f"workflow.approval.{body.decision}", entity="approval", entity_id=approval.id,
          detail={"run_id": str(run.id), "note": body.note})
    await db.commit()
    return {"run": _run_out(run), "approval_status": approval.status}


@router.post("/automations", status_code=201)
async def create_automation(body: AutomationCreateIn, principal: Principal = Depends(require(ROLE_ADMIN)), db: AsyncSession = Depends(get_db)):
    try:
        wid = uuid.UUID(body.tenant_workflow_id)
        ZoneInfo(body.timezone)
    except (ValueError, ZoneInfoNotFoundError) as exc:
        raise ApiError(422, "invalid_automation", "Workflow ID or timezone is invalid") from exc
    if body.trigger_type == "weekly" and any(day < 0 or day > 6 for day in body.weekdays):
        raise ApiError(422, "invalid_automation", "Weekdays must use Monday=0 through Sunday=6")
    workflow = (await db.execute(select(TenantWorkflow).where(
        TenantWorkflow.id == wid, TenantWorkflow.tenant_id == principal.tenant_id, TenantWorkflow.enabled.is_(True),
    ))).scalar_one_or_none()
    if workflow is None:
        raise not_found("workflow")
    limits = ((principal.tenant.settings or {}).get("commercial") or {}).get("limits") or {}
    schedule_limit = limits.get("max_scheduled_automations")
    if schedule_limit is not None:
        enabled_count = int(await db.scalar(select(func.count()).select_from(Automation).where(
            Automation.tenant_id == principal.tenant_id, Automation.enabled.is_(True),
        )) or 0)
        if enabled_count >= int(schedule_limit):
            raise ApiError(429, "automation_quota_exceeded", "Workspace scheduled automation limit has been reached")
    webhook_secret = secrets.token_urlsafe(32) if body.trigger_type == "webhook" else None
    schedule_triggers = {"interval", "poll", "daily", "weekly"}
    if body.trigger_type in ("interval", "poll"):
        trigger_config = {"interval_minutes": body.interval_minutes, "failure_notify": body.failure_notify}
    elif body.trigger_type == "webhook":
        trigger_config = {"secret_encrypted": encrypt_secret(webhook_secret), "failure_notify": body.failure_notify}
    elif body.trigger_type == "record_change":
        trigger_config = {"record_type": body.record_type, "actions": body.record_actions,
                          "failure_notify": body.failure_notify}
    elif body.trigger_type == "workflow_completed":
        if body.source_workflow_id:
            try:
                source_id = uuid.UUID(body.source_workflow_id)
            except ValueError as exc:
                raise ApiError(422, "invalid_automation", "source_workflow_id must be a workflow ID") from exc
            source = (await db.execute(select(TenantWorkflow).where(
                TenantWorkflow.id == source_id, TenantWorkflow.tenant_id == principal.tenant_id,
            ))).scalar_one_or_none()
            if source is None:
                raise not_found("source workflow")
        trigger_config = {"source_workflow_id": body.source_workflow_id,
                          "allow_self": body.allow_self_trigger, "failure_notify": body.failure_notify}
    else:
        trigger_config = {"run_at_local": body.run_at_local,
                          "weekdays": body.weekdays if body.trigger_type == "weekly" else list(range(7)),
                          "failure_notify": body.failure_notify}
    automation = Automation(
        tenant_id=principal.tenant_id, tenant_workflow_id=wid, owner_id=principal.user.id,
        name=body.name, trigger_type=body.trigger_type, trigger_config=trigger_config,
        workflow_version_id=workflow.workflow_version_id,
        timezone=body.timezone, inputs=body.inputs, enabled=False, max_runs_per_day=body.max_runs_per_day,
        concurrency_limit=body.concurrency_limit, idempotency_prefix=uuid.uuid4().hex,
    )
    automation.next_run_at = next_automation_run(automation, utcnow()) if body.trigger_type in schedule_triggers else None
    db.add(automation)
    audit(db, tenant_id=principal.tenant_id, actor_type="user", actor_id=principal.user.id,
          action="automation.create", entity="automation", entity_id=automation.id, detail={"trigger": body.trigger_type})
    await db.commit()
    result = {"id": str(automation.id), "enabled": automation.enabled,
              "trigger_type": automation.trigger_type, "next_run_at": None}
    if webhook_secret:
        result["webhook_url"] = f"/api/v1/webhooks/inbound/{automation.id}"
        result["signing_secret"] = webhook_secret
    return result


@router.get("/automations")
async def list_automations(principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(Automation).where(Automation.tenant_id == principal.tenant_id).order_by(Automation.created_at.desc()))).scalars()
    return {"items": [{"id": str(a.id), "tenant_workflow_id": str(a.tenant_workflow_id), "name": a.name,
                       "trigger_type": a.trigger_type, "trigger_config": {k: v for k, v in a.trigger_config.items() if k != "secret_encrypted"}, "timezone": a.timezone,
                       "enabled": a.enabled, "next_run_at": a.next_run_at.isoformat() if a.next_run_at else None,
                       "last_run_at": a.last_run_at.isoformat() if a.last_run_at else None} for a in rows]}


@router.post("/automations/{automation_id}/{action}")
async def automation_action(automation_id: str, action: str, principal: Principal = Depends(require(ROLE_ADMIN)), db: AsyncSession = Depends(get_db)):
    try:
        aid = uuid.UUID(automation_id)
    except ValueError as exc:
        raise not_found("automation") from exc
    automation = (await db.execute(select(Automation).where(Automation.id == aid, Automation.tenant_id == principal.tenant_id))).scalar_one_or_none()
    if automation is None:
        raise not_found("automation")
    if action == "pause":
        automation.enabled = False
    elif action == "resume":
        limits = ((principal.tenant.settings or {}).get("commercial") or {}).get("limits") or {}
        schedule_limit = limits.get("max_scheduled_automations")
        if schedule_limit is not None:
            enabled_count = int(await db.scalar(select(func.count()).select_from(Automation).where(
                Automation.tenant_id == principal.tenant_id, Automation.enabled.is_(True), Automation.id != automation.id,
            )) or 0)
            if enabled_count >= int(schedule_limit):
                raise ApiError(429, "automation_quota_exceeded", "Workspace scheduled automation limit has been reached")
        automation.enabled = True
        automation.next_run_at = next_automation_run(automation, utcnow()) if automation.trigger_type in ("interval", "poll", "daily", "weekly") else None
    else:
        raise not_found("automation action")
    audit(db, tenant_id=principal.tenant_id, actor_type="user", actor_id=principal.user.id,
          action=f"automation.{action}", entity="automation", entity_id=automation.id)
    await db.commit()
    return {"id": str(automation.id), "enabled": automation.enabled, "next_run_at": automation.next_run_at.isoformat() if automation.next_run_at else None}


@router.post("/webhooks/inbound/{automation_id}", status_code=202)
async def trigger_webhook_automation(automation_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    try:
        aid = uuid.UUID(automation_id)
    except ValueError as exc:
        raise not_found("webhook automation") from exc
    automation = await db.get(Automation, aid)
    if automation is None or automation.trigger_type != "webhook" or not automation.enabled:
        raise not_found("webhook automation")
    tenant = await db.get(Tenant, automation.tenant_id)
    workflow = await db.get(TenantWorkflow, automation.tenant_workflow_id)
    version_id = automation.workflow_version_id or (workflow.workflow_version_id if workflow else None)
    version = await db.get(WorkflowVersion, version_id) if version_id else None
    if tenant is None or tenant.status != "active" or workflow is None or not workflow.enabled or version is None:
        raise ApiError(410, "webhook_unavailable", "Webhook automation is unavailable")
    raw_body = await request.body()
    if not raw_body or len(raw_body) > 1_000_000:
        raise ApiError(413, "webhook_payload_too_large", "Webhook payload must be between 1 byte and 1 MB")
    timestamp = request.headers.get("x-layerflow-timestamp", "")
    signature = request.headers.get("x-layerflow-signature", "")
    event_id = request.headers.get("x-layerflow-event-id", "")
    if not re.fullmatch(r"\d{10,12}", timestamp) or not re.fullmatch(r"[A-Za-z0-9._:-]{1,80}", event_id):
        raise ApiError(401, "invalid_webhook_signature", "Webhook timestamp or event ID is invalid")
    if abs(int(utcnow().timestamp()) - int(timestamp)) > 300:
        raise ApiError(401, "webhook_timestamp_expired", "Webhook timestamp is outside the five-minute acceptance window")
    secret = decrypt_secret((automation.trigger_config or {}).get("secret_encrypted", ""))
    expected = hmac.new((secret or "").encode(), timestamp.encode() + b"." + event_id.encode() + b"." + raw_body, hashlib.sha256).hexdigest()
    if not secret or not constant_time_equals(expected, signature.removeprefix("sha256=")):
        raise ApiError(401, "invalid_webhook_signature", "Webhook signature is invalid")
    allowed, retry = await hit_shared(db, f"inbound-webhook:{automation.id}:{client_ip(request)}", 120, 60)
    if not allowed:
        raise ApiError(429, "rate_limited", "Webhook rate limit exceeded", {"retry_after_s": round(retry, 1)})
    try:
        inputs = json.loads(raw_body)
    except (ValueError, UnicodeDecodeError) as exc:
        raise ApiError(400, "invalid_webhook_json", "Webhook body must be valid JSON") from exc
    if not isinstance(inputs, dict):
        raise ApiError(422, "workflow_input_invalid", "Webhook body must be a JSON object")
    validate_schema(version.input_schema, inputs, code="workflow_input_invalid")
    key = f"{automation.idempotency_prefix}:{event_id}"
    existing = (await db.execute(select(WorkflowRun).where(
        WorkflowRun.tenant_id == tenant.id, WorkflowRun.idempotency_key == key,
    ))).scalar_one_or_none()
    if existing:
        if existing.input != inputs or existing.tenant_workflow_id != workflow.id:
            raise conflict("idempotency_conflict", "Webhook event ID was already used with a different payload")
        return {"run": _run_out(existing), "deduplicated": True}
    recent = int(await db.scalar(select(func.count()).select_from(WorkflowRun).where(
        WorkflowRun.tenant_id == tenant.id,
        WorkflowRun.idempotency_key.like(f"{automation.idempotency_prefix}:%"),
        WorkflowRun.created_at >= utcnow() - timedelta(days=1),
    )) or 0)
    if recent >= automation.max_runs_per_day:
        raise ApiError(429, "automation_run_limit", "Webhook automation daily run limit has been reached")
    active = int(await db.scalar(select(func.count()).select_from(WorkflowRun).where(
        WorkflowRun.tenant_id == tenant.id,
        WorkflowRun.idempotency_key.like(f"{automation.idempotency_prefix}:%"),
        WorkflowRun.status.in_(("queued", "running", "retrying", "waiting_approval")),
    )) or 0)
    if active >= automation.concurrency_limit:
        raise ApiError(429, "automation_concurrency_limit", "Webhook automation concurrency limit has been reached")
    from app.services.workflow_runs import create_workflow_run

    run, deduplicated = await create_workflow_run(
        db, tenant=tenant, workflow=workflow, input_data=inputs, idempotency_key=key,
        trigger_type="webhook", actor_type="webhook", actor_id=str(automation.id), source="webhook",
    )
    if not deduplicated:
        automation.last_run_at = utcnow()
        audit(db, tenant_id=tenant.id, actor_type="webhook", actor_id=str(automation.id),
            action="automation.webhook.trigger", entity="workflow_run", entity_id=run.id,
            detail={"automation_id": str(automation.id), "event_id": event_id})
    await db.commit()
    return {"run": _run_out(run), "deduplicated": deduplicated}
