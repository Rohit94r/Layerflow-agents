"""Helpers for testing Aentazo agents.

Unit test of one runner (no run, nothing persisted, mocked internet, mock model):

    async def test_keyword_expand(tenant):
        async with agent_call(tenant, "keyword_expand", config={"cities": ["pune"]}) as call:
            out = await run_agent(call, [FlowItem(title="seed")])

`agent_call` builds the same AgentCall the team runner builds (allowlisted tools, model role, budget). Pass
`persist=True` to let tools write (datasets, content); the call then behaves like a real run without a run id.

End-to-end through the API + worker: `activate(authed, "seo")` installs a team in the test workspace and returns
its report ({agents: [{id, key}], pipelines: [{id, key}], datasets: [...]}); run a pipeline and `await worker.drain()`.
"""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from typing import Any

from aentazo.harness.budgets import Budget
from aentazo.harness.context import AgentCall
from aentazo.harness.registry import get_registry, resolve_runner
from aentazo.harness.teams import model_for
from aentazo.core.agent import AgentContext, TenantSnapshot
from aentazo.platform.flow import FlowItem
from aentazo.platform.runtime import RunContext, StepAgent
from aentazo.providers.registry import get_provider

API = "/api/v1"


def primary_of(key: str) -> str:
    """The first primary agent whose composition uses sub-agent `key` (or `key` itself for a primary)."""
    reg = get_registry()
    m = reg.get(key)
    assert m is not None, f"no manifest for {key}: {reg.problems}"
    if m.is_primary:
        return key
    for p in reg.primaries():
        if any(s.use == key for s in reg.composition_of(p.key)):
            return p.key
    raise AssertionError(f"sub-agent {key} is not used by any primary agent")


@asynccontextmanager
async def agent_call(tenant, key: str, *, config: dict[str, Any] | None = None, primary: str | None = None, persist: bool = False,
                     shared: dict[str, Any] | None = None, domain: str = "collegeapplier.example.com", tools: list[str] | None = None,
                     step: dict[str, Any] | None = None):
    from tests.conftest import make_fetcher

    reg = get_registry()
    m = reg.get(key)
    assert m is not None, f"no manifest for {key}: {reg.problems}"
    p = reg.get(primary or primary_of(key))
    assert p is not None
    fetcher = make_fetcher()
    rctx = RunContext(
        agent_ctx=AgentContext(tenant=TenantSnapshot.of(tenant), provider=get_provider(), fetcher=fetcher),
        agent=StepAgent(id=str(uuid.uuid4()), name=p.name, kind=m.key, model=model_for(m, p, None),
                        tools=list(tools if tools is not None else m.tools_allowlist), limits={}),
        persist=persist, workspace_name=tenant.name, workspace_domain=domain, step=step if step is not None else {},
    )
    call = AgentCall(rctx=rctx, manifest=m, primary=p, config=dict(config or {}), budget=Budget(limits=m.budgets.as_dict(), label=m.name),
                     shared=shared if shared is not None else {}, scratch={}, path="1.1")
    try:
        yield call
    finally:
        await fetcher.close()


async def run_agent(call: AgentCall, items: list[FlowItem] | None = None) -> list[FlowItem]:
    runner = resolve_runner(call.manifest.runner or "")
    return list(await runner(call, list(items or [])))


async def activate(authed, team: str, overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    r = await authed.post(f"{API}/teams/{team}/activate", json={"overrides": overrides or {}})
    assert r.status_code == 200, r.text
    return r.json()


def agent_id(report: dict[str, Any], key: str) -> str:
    return next(a["id"] for a in report["agents"] if a["key"] == key)


def pipeline_id(report: dict[str, Any], key: str) -> str:
    return next(p["id"] for p in report["pipelines"] if p["key"] == key)
