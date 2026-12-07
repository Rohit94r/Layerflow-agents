"""Settings endpoints: versioned prompts (every agent's system prompt can be edited per workspace, every save is a
new version, any version can be re-activated) and the workspace's model roles (fast / writer overrides + a test)."""

from __future__ import annotations

import time

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from aentazo.api.accounts import ModelsIn, ModelTestIn, PromptActivate, PromptPut
from aentazo.core.audit import audit
from aentazo.core.config import get_settings
from aentazo.core.deps import ROLE_ADMIN, ROLE_CONTENT, Principal, current_principal, get_db, require
from aentazo.core.errors import ApiError
from aentazo.models import Tenant
from aentazo.providers.registry import get_provider
from aentazo.services import prompts as prompt_store

router = APIRouter(prefix="/settings", tags=["settings"])


# ---------------- prompts ----------------
@router.get("/prompts")
async def list_prompts(principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    items = []
    for key in prompt_store.list_keys():
        ref = await prompt_store.get_prompt(db, principal.tenant_id, key)
        items.append({"key": key, "version": ref.version, "source": ref.source, "chars": len(ref.body)})
    return {"items": items}


@router.post("/prompts/{key:path}/activate")
async def activate_prompt(key: str, body: PromptActivate, principal: Principal = Depends(require(ROLE_ADMIN)), db: AsyncSession = Depends(get_db)):
    if key not in prompt_store.list_keys():
        raise ApiError(404, "not_found", "Prompt not found")
    await prompt_store.activate(db, principal.tenant_id, key, body.version_id)
    audit(db, tenant_id=principal.tenant_id, actor_type="user", actor_id=principal.user.id, action="prompt.activate", entity="prompt",
          entity_id=key, detail={"version_id": body.version_id})
    await db.commit()
    return await get_prompt(key, principal, db)


@router.get("/prompts/{key:path}")
async def get_prompt(key: str, principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    if key not in prompt_store.list_keys():
        raise ApiError(404, "not_found", "Prompt not found")
    ref = await prompt_store.get_prompt(db, principal.tenant_id, key)
    return {
        "key": key,
        "active": {"version": ref.version, "body": ref.body, "source": ref.source, "id": ref.id or "file"},
        "versions": await prompt_store.versions(db, principal.tenant_id, key),
    }


@router.put("/prompts/{key:path}")
async def put_prompt(key: str, body: PromptPut, principal: Principal = Depends(require(ROLE_ADMIN)), db: AsyncSession = Depends(get_db)):
    if key not in prompt_store.list_keys():
        raise ApiError(404, "not_found", "Prompt not found")
    row = await prompt_store.save_version(db, principal.tenant_id, key, body.body, user_id=principal.user.id, note=body.note)
    audit(db, tenant_id=principal.tenant_id, actor_type="user", actor_id=principal.user.id, action="prompt.save", entity="prompt",
          entity_id=key, detail={"version": row.version, "note": body.note})
    await db.commit()
    return await get_prompt(key, principal, db)


# ---------------- models ----------------
@router.get("/models")
async def get_models(principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    s = get_settings()
    tenant = await db.get(Tenant, principal.tenant_id)
    overrides = dict((tenant.settings or {}).get("platform_models") or {})
    provider = get_provider()
    h = await provider.health()
    return {
        "provider": provider.name,
        "base_url": h.base_url,
        "reachable": h.ok,
        "available": h.models,
        "defaults": {"fast": s.model_fast, "writer": s.model_writer, "embed": s.model_embed, "vision": s.model_vision or None,
                     "num_ctx": s.model_num_ctx, "timeout_s": s.model_timeout_s, "concurrency": s.model_concurrency},
        "workspace": {"fast": overrides.get("fast"), "writer": overrides.get("writer")},
        "effective": {"fast": overrides.get("fast") or s.model_fast, "writer": overrides.get("writer") or s.model_writer},
        "detail": h.detail,
    }


@router.post("/models")
async def set_models(body: ModelsIn, principal: Principal = Depends(require(ROLE_ADMIN)), db: AsyncSession = Depends(get_db)):
    tenant = await db.get(Tenant, principal.tenant_id)
    overrides = {k: v.strip() for k, v in body.model_dump(exclude_none=True).items() if isinstance(v, str) and v.strip()}
    tenant.settings = {**(tenant.settings or {}), "platform_models": overrides}
    audit(db, tenant_id=tenant.id, actor_type="user", actor_id=principal.user.id, action="settings.models", entity="tenant",
          entity_id=tenant.id, detail={"platform_models": overrides})
    await db.commit()
    return await get_models(principal, db)


@router.post("/models/test")
async def test_model(body: ModelTestIn | None = None, principal: Principal = Depends(require(ROLE_CONTENT)), db: AsyncSession = Depends(get_db)):
    provider = get_provider()
    tenant = await db.get(Tenant, principal.tenant_id)
    model = (body.model if body else None) or ((tenant.settings or {}).get("platform_models") or {}).get("fast") or get_settings().model_fast
    h = await provider.health()
    if not h.ok:
        return {"ok": False, "model": model, "models": [], "latency_ms": None, "error": h.detail or "Provider unreachable", "sample": None}
    started = time.perf_counter()
    try:
        res = await provider.generate(
            model=model, system="You are a terse assistant.", prompt='Reply with the JSON object {"ok": true, "reply": "pong"} and nothing else.',
            schema={"type": "object", "properties": {"ok": {"type": "boolean"}, "reply": {"type": "string"}}, "required": ["ok"]},
            temperature=0.0, max_tokens=20, timeout_s=120, task="smoke",
        )
        return {"ok": True, "model": model, "models": h.models, "latency_ms": int((time.perf_counter() - started) * 1000),
                "sample": res.text[:200], "completion_tokens": res.completion_tokens, "error": None}
    except Exception as exc:  # surface the provider's message verbatim
        return {"ok": False, "model": model, "models": h.models, "latency_ms": int((time.perf_counter() - started) * 1000), "sample": None,
                "error": str(exc)[:300]}
