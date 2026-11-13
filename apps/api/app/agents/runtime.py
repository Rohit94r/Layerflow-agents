"""Code-backed tenant agent execution. Agent definitions cannot load arbitrary tenant code."""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from typing import Any

from jsonschema import Draft202012Validator
from sqlalchemy import func, select

from app.core.db import session_factory, utcnow
from app.core.errors import ApiError
from app.models import AgentDefinition, AgentVersion, ModelRun, Tenant, TenantAgent
from app.providers.registry import GuardedProvider
from app.services import model_policy as policy_store
from app.services.tenant_settings import agent_model


async def json_transform(data: dict[str, Any], *, provider: GuardedProvider, tenant: Tenant, agent: TenantAgent, version: AgentVersion) -> dict[str, Any]:
    if len(json.dumps(data, ensure_ascii=False, default=str)) > 120_000:
        raise ApiError(413, "agent_input_too_large", "Agent input exceeds 120 KB")
    allowed = version.input_schema or {"type": "object"}
    errors = list(Draft202012Validator(allowed).iter_errors(data))
    if errors:
        raise ApiError(422, "agent_input_invalid", errors[0].message)
    model_policy = {**version.model_policy, **(agent.config or {}).get("model_policy", {})}
    task_config = agent_model(tenant.settings, "workflow")
    workspace_policy = policy_store.tenant_policy(tenant)
    model = policy_store.resolve_model(
        workspace_policy, explicit=model_policy.get("model"), fallback=str(task_config["model"]),
    )
    policy_store.enforce(workspace_policy, model=model, provider=provider.name)
    allowed_models = model_policy.get("allowed_models")
    if allowed_models and model not in allowed_models:
        raise ApiError(403, "model_not_allowed", "Configured model is not allowed for this agent instance")
    schema = data.get("output_schema") or version.output_schema or {"type": "object"}
    Draft202012Validator.check_schema(schema)
    instruction = str(data.get("instruction") or "Transform the input into the requested JSON output.")[:12000]
    source = data.get("data")
    prompt = "Return only JSON matching the supplied schema. Do not call tools or claim actions were performed.\n\n"
    prompt += "Output schema:\n" + json.dumps(schema, ensure_ascii=False) + "\n\nInstruction:\n" + instruction
    prompt += "\n\nInput data:\n" + json.dumps(source, ensure_ascii=False, default=str)[:100_000]
    max_tokens = policy_store.clamp_max_tokens(
        workspace_policy, min(int(model_policy.get("max_tokens", task_config.get("max_tokens", 1200))), version.token_limit),
    )
    token_budget = (((tenant.settings or {}).get("commercial") or {}).get("limits") or {}).get("max_monthly_model_tokens")
    if token_budget is not None:
        month_start = utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        async with session_factory()() as db:
            used = int(await db.scalar(select(func.coalesce(func.sum(
                func.coalesce(ModelRun.prompt_tokens, 0) + func.coalesce(ModelRun.completion_tokens, 0)), 0,
            )).where(ModelRun.tenant_id == tenant.id, ModelRun.created_at >= month_start)) or 0)
        remaining = int(token_budget) - used
        estimated_input = max(1, len(prompt) // 4)
        if remaining <= estimated_input:
            raise ApiError(429, "model_token_quota_exceeded", "Workspace monthly model token limit has been reached")
        max_tokens = min(max_tokens, remaining - estimated_input)
    started = time.perf_counter()
    result = await asyncio.wait_for(provider.generate(
        model=model, system="You are a constrained data transformation agent.", prompt=prompt,
        schema=schema, temperature=float(task_config.get("temperature", 0.2)),
        max_tokens=max_tokens,
        timeout_s=version.timeout_seconds, num_ctx=int(task_config.get("num_ctx", 4096)),
        task="workflow", context={"tenant": tenant.slug, "agent": "agent.json_transform"},
    ), timeout=version.timeout_seconds + 3)
    try:
        output = json.loads(result.text)
    except ValueError as exc:
        raise ApiError(502, "agent_output_invalid", "Model did not return valid JSON") from exc
    errors = list(Draft202012Validator(schema).iter_errors(output))
    if errors:
        raise ApiError(502, "agent_output_invalid", errors[0].message)
    elapsed = int((time.perf_counter() - started) * 1000)
    async with session_factory()() as db:
        db.add(ModelRun(
            tenant_id=tenant.id, agent="agent.json_transform", model=result.model, provider=result.provider,
            params={"max_tokens": max_tokens},
            input_hash=hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest(),
            output_hash=hashlib.sha256(json.dumps(output, sort_keys=True, default=str).encode()).hexdigest(),
            output=output, prompt_tokens=result.prompt_tokens, completion_tokens=result.completion_tokens,
            latency_ms=result.latency_ms or elapsed, repairs=0, created_at=utcnow(),
        ))
        await db.commit()
    return output


HANDLERS = {"agent.json_transform": json_transform}


async def execute_agent(slug: str, data: dict[str, Any], *, provider: GuardedProvider, tenant_id) -> dict[str, Any]:
    handler = HANDLERS.get(slug)
    if handler is None:
        raise ApiError(403, "agent_not_allowed", f"Agent '{slug}' is not registered")
    async with session_factory()() as db:
        tenant = await db.get(Tenant, tenant_id)
        row = (await db.execute(select(TenantAgent, AgentVersion)
            .join(AgentVersion, AgentVersion.id == TenantAgent.version_id)
            .join(AgentDefinition, AgentDefinition.id == TenantAgent.agent_id)
            .where(AgentDefinition.slug == slug, TenantAgent.tenant_id == tenant_id,
                   TenantAgent.enabled.is_(True), AgentVersion.lifecycle == "active"))).first()
        if tenant is None or row is None:
            raise ApiError(403, "agent_not_enabled", f"Agent '{slug}' is not enabled for this workspace")
        agent, version = row
        db.expunge(tenant)
        db.expunge(agent)
        db.expunge(version)
    return await handler(data, provider=provider, tenant=tenant, agent=agent, version=version)
