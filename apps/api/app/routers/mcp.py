"""Minimal MCP (Model Context Protocol) JSON-RPC endpoint.

The endpoint is deliberately small and tenant-scoped: it exposes read tools over
workflows/runs and a single mutating tool (``start_workflow``) that reuses the
same run-creation service as REST, so idempotency, metering and audit behave
identically. It never accepts arbitrary code, URLs or tool names.

Transport: ``POST /api/v1/mcp`` with a JSON-RPC 2.0 body. Streamable HTTP
sessions are not implemented; each request is authenticated independently by
the normal API-key dependency (scope ``api.read``, plus ``workflow.run`` for the
mutating tool).
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import Principal, current_principal, get_db
from app.core.errors import ApiError, not_found
from app.models import ApprovalRequest, TenantWorkflow, WorkflowDefinition, WorkflowRun, WorkflowVersion
from app.packs.catalog import PACKS

router = APIRouter(tags=["mcp"])

PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "layerflow-agents", "version": "1.0.0"}

_TOOLS = [
    {
        "name": "list_workflows",
        "description": "List the workflows installed in this workspace, including input schemas.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "list_runs",
        "description": "List recent workflow runs for this workspace.",
        "inputSchema": {
            "type": "object",
            "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 100}},
            "additionalProperties": False,
        },
    },
    {
        "name": "get_run",
        "description": "Read one workflow run, its steps and pending approvals.",
        "inputSchema": {
            "type": "object",
            "properties": {"run_id": {"type": "string"}},
            "required": ["run_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "list_workflow_packs",
        "description": "List the code-backed workflow packs available on this installation.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "start_workflow",
        "description": "Start a workflow run. Requires an API key with the workflow.run scope.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "workflow_id": {"type": "string", "description": "Tenant workflow ID from list_workflows"},
                "input": {"type": "object"},
                "idempotency_key": {"type": "string", "maxLength": 128},
            },
            "required": ["workflow_id", "input"],
            "additionalProperties": False,
        },
    },
]


def _run_out(run: WorkflowRun) -> dict[str, Any]:
    return {
        "id": str(run.id), "tenant_workflow_id": str(run.tenant_workflow_id),
        "status": run.status, "trigger_type": run.trigger_type, "input": run.input,
        "output": run.output, "error": run.error,
        "created_at": run.created_at.isoformat(),
        "finished_at": run.finished_at.isoformat() if run.finished_at else None,
    }


def _content(payload: Any) -> dict[str, Any]:
    import json

    return {"content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False, default=str)}],
            "structuredContent": payload if isinstance(payload, dict) else {"result": payload}}


async def _call_tool(name: str, arguments: dict[str, Any], *, principal: Principal, db: AsyncSession) -> dict[str, Any]:
    if name == "list_workflows":
        rows = (await db.execute(
            select(TenantWorkflow, WorkflowVersion, WorkflowDefinition)
            .join(WorkflowVersion, WorkflowVersion.id == TenantWorkflow.workflow_version_id)
            .join(WorkflowDefinition, WorkflowDefinition.id == WorkflowVersion.workflow_id)
            .where(TenantWorkflow.tenant_id == principal.tenant_id)
            .order_by(TenantWorkflow.created_at.desc())
        )).all()
        return _content({"items": [{
            "id": str(workflow.id), "name": workflow.name, "slug": definition.slug,
            "version": version.version, "input_schema": version.input_schema,
        } for workflow, version, definition in rows]})

    if name == "list_runs":
        limit = max(1, min(int(arguments.get("limit") or 20), 100))
        rows = (await db.execute(
            select(WorkflowRun).where(WorkflowRun.tenant_id == principal.tenant_id)
            .order_by(WorkflowRun.created_at.desc()).limit(limit)
        )).scalars()
        return _content({"items": [_run_out(run) for run in rows]})

    if name == "get_run":
        try:
            rid = uuid.UUID(str(arguments.get("run_id", "")))
        except ValueError as exc:
            raise not_found("workflow run") from exc
        run = (await db.execute(select(WorkflowRun).where(
            WorkflowRun.id == rid, WorkflowRun.tenant_id == principal.tenant_id,
        ))).scalar_one_or_none()
        if run is None:
            raise not_found("workflow run")
        approvals = (await db.execute(select(ApprovalRequest).where(ApprovalRequest.run_id == run.id))).scalars()
        return _content({"run": _run_out(run), "approvals": [{
            "id": str(a.id), "step_key": a.step_key, "status": a.status,
        } for a in approvals]})

    if name == "list_workflow_packs":
        return _content({"items": [{
            "slug": slug, "version": pack["version"], "name": pack["name"],
            "workflows": [w["slug"] for w in pack.get("workflows", [])],
        } for slug, pack in PACKS.items()]})

    if name == "start_workflow":
        if principal.api_key_id is not None and "workflow.run" not in principal.api_key_scopes:
            raise ApiError(403, "api_key_scope_denied", "MCP API key is missing scope 'workflow.run'")
        try:
            wid = uuid.UUID(str(arguments.get("workflow_id", "")))
        except ValueError as exc:
            raise not_found("workflow") from exc
        workflow = (await db.execute(select(TenantWorkflow).where(
            TenantWorkflow.id == wid, TenantWorkflow.tenant_id == principal.tenant_id,
            TenantWorkflow.enabled.is_(True),
        ))).scalar_one_or_none()
        if workflow is None:
            raise not_found("workflow")
        input_data = arguments.get("input")
        if not isinstance(input_data, dict):
            raise ApiError(422, "workflow_input_invalid", "input must be a JSON object")
        idempotency_key = arguments.get("idempotency_key")
        if idempotency_key is not None and (not isinstance(idempotency_key, str) or len(idempotency_key) > 128):
            raise ApiError(422, "invalid_idempotency_key", "idempotency_key must be a string of at most 128 characters")
        from app.services.workflow_runs import create_workflow_run

        run, deduplicated = await create_workflow_run(
            db, tenant=principal.tenant, workflow=workflow, input_data=input_data,
            idempotency_key=idempotency_key, trigger_type="mcp",
            actor_type="api_key" if principal.api_key_id else "user",
            actor_id=principal.api_key_id or principal.user.id, source="mcp",
        )
        await db.commit()
        return _content({"run": _run_out(run), "deduplicated": deduplicated})

    raise ApiError(404, "mcp_tool_not_found", f"Unknown tool '{name}'")


def _error(request_id: Any, code: int, message: str, data: Any = None) -> dict[str, Any]:
    error: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        error["data"] = data
    return {"jsonrpc": "2.0", "id": request_id, "error": error}


@router.get("/mcp")
async def mcp_discovery(principal: Principal = Depends(current_principal)):
    """Non-standard discovery helper for clients that probe with GET."""
    return {
        "server": SERVER_INFO, "protocol_version": PROTOCOL_VERSION,
        "transport": {"type": "streamable-http", "endpoint": "/api/v1/mcp", "method": "POST"},
        "tools": [{"name": t["name"], "description": t["description"]} for t in _TOOLS],
    }


@router.post("/mcp")
async def mcp_endpoint(payload: dict[str, Any], principal: Principal = Depends(current_principal),
                       db: AsyncSession = Depends(get_db)):
    if not isinstance(payload, dict) or payload.get("jsonrpc") != "2.0" or not isinstance(payload.get("method"), str):
        return _error(payload.get("id") if isinstance(payload, dict) else None, -32600, "Invalid Request")
    method = payload["method"]
    request_id = payload.get("id")
    params = payload.get("params") or {}

    if method == "initialize":
        return {"jsonrpc": "2.0", "id": request_id, "result": {
            "protocolVersion": PROTOCOL_VERSION,
            "serverInfo": SERVER_INFO,
            "capabilities": {"tools": {"listChanged": False}},
        }}
    if method in ("notifications/initialized", "notifications/cancelled"):
        return {"jsonrpc": "2.0", "id": request_id, "result": {}}
    if method == "ping":
        return {"jsonrpc": "2.0", "id": request_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": request_id, "result": {"tools": _TOOLS}}
    if method == "tools/call":
        name = params.get("name") if isinstance(params, dict) else None
        arguments = params.get("arguments") if isinstance(params, dict) else None
        if not isinstance(name, str) or not isinstance(arguments, dict):
            return _error(request_id, -32602, "Invalid params: name and arguments are required")
        if name not in {tool["name"] for tool in _TOOLS}:
            return _error(request_id, -32601, f"Unknown tool '{name}'")
        try:
            result = await _call_tool(name, arguments, principal=principal, db=db)
        except ApiError as exc:
            await db.rollback()
            return _error(request_id, -32000, exc.message, {"code": exc.code, "status": exc.status})
        return {"jsonrpc": "2.0", "id": request_id, "result": result}
    return _error(request_id, -32601, f"Method '{method}' not found")
