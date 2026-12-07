"""Harness units: manifest validation, budgets, code-patch rules, and the runtime resuming a run after a worker died
mid-run (finished steps are not redone)."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from aentazo.harness.budgets import Budget, BudgetExceeded, clamp_budgets
from aentazo.harness.manifest import BUDGET_CEILING, ManifestError, parse_manifest
from aentazo.harness.repo_rules import FileChange, Patch, PatchRejected, check_path
from aentazo.core.db import session_factory
from aentazo.models import PipelineRun

API = "/api/v1"
BASE = {"key": "demo_agent", "name": "Demo", "team": "seo", "kind": "subagent", "group": "plan", "description": "d",
        "runner": "x.y.run", "contract": "packages/contracts/schemas/agents/demo_agent.json", "model": "none", "version": "1.0.0"}


def test_manifest_validation_lists_every_problem():
    with pytest.raises(ManifestError) as err:
        parse_manifest({**BASE, "key": "Bad Key", "model": "gpt", "tools_allowlist": ["not a tool"], "budgets": {"max_tokens": 0},
                        "on_error": "explode", "version": "1"}, "inline", known_tools={"web.fetch"})
    text = " ".join(err.value.problems)
    for needle in ("snake_case", "model must be", "not a valid tool key", "budgets.max_tokens", "on_error", "semver"):
        assert needle in text, needle


def test_manifest_defaults_deny_by_default_and_code_patch_always_gated():
    m = parse_manifest({**BASE, "approval": {"publish": False, "code_patch": False}, "client_overridable": ["approval"]}, "inline")
    assert m.tools_allowlist == ()
    assert m.needs_approval("code_patch", {"approve_code_patch": False}) is True
    assert m.needs_approval("publish") is False
    assert m.needs_approval("publish", {"approve_publish": True}) is True
    assert m.budgets.max_model_calls == 0, "a sub-agent without a model has no model budget"
    with pytest.raises(ManifestError):
        parse_manifest({**BASE, "model": "fast"}, "inline")  # a model user needs a versioned prompt file


def test_budgets_refuse_before_the_call_and_clamp_overrides():
    team = Budget(limits={"max_model_calls": 2, "max_tokens": 1000, "max_tool_calls": 1, "max_items": 5}, label="team")
    child = team.child({"max_model_calls": 5, "max_tokens": 5000, "max_tool_calls": 5, "max_items": 50}, label="child")
    child.check_tool()
    child.charge_tool()
    with pytest.raises(BudgetExceeded) as err:
        child.check_tool()
    assert err.value.label == "team" and err.value.what == "max_tool_calls"
    with pytest.raises(BudgetExceeded):
        child.check_model(1200)  # would exceed the team's 1000 tokens
    child.check_model(400)
    child.charge_model(400)
    assert team.tokens == 400 and team.model_calls == 1
    assert child.max_items() == 5
    clamped = clamp_budgets({"max_model_calls": 10, "max_tokens": 100, "max_tool_calls": 5, "timeout_s": 60, "max_items": 5},
                            {"max_tool_calls": 10**9, "max_items": -3, "max_tokens": "x"})
    assert clamped["max_tool_calls"] == BUDGET_CEILING["max_tool_calls"] and clamped["max_items"] == 5 and clamped["max_tokens"] == 100


def test_code_patch_rules():
    check_path("app/colleges/pune/page.tsx")
    check_path("app/layout.tsx")
    for bad in ("package.json", ".env.local", "app/../secrets.txt", "migrations/0001.py", "public/logo.png", "lib/db.ts"):
        with pytest.raises(PatchRejected):
            check_path(bad)
    small = Patch("Pune metadata", [FileChange("app/pune/page.tsx", "export default 1\n", "export const metadata = {}\nexport default 1\n")])
    assert small.validate() == [] and small.diff_lines() == 1 and "+export const metadata" in small.diff()
    assert "-export const metadata" in small.rollback()
    big = Patch("Too big", [FileChange(f"app/p{i}/page.tsx", "", "x\n" * 30) for i in range(11)])
    problems = big.validate()
    assert any("max 10" in p for p in problems) and any("max 200" in p for p in problems)


async def test_worker_crash_resumes_after_the_last_finished_step(authed, worker):
    from tests.test_platform import create_agent, create_pipeline

    a1 = await create_agent(authed, "Clean 1", "data_transform", {})
    a2 = await create_agent(authed, "Clean 2", "data_transform", {})
    pipe = await create_pipeline(authed, "Two steps", [a1, a2], approval=False)
    run = (await authed.post(f"{API}/pipelines/{pipe['id']}/run", json={"input": {"text": "hello world", "title": "Hello"}})).json()
    # Simulate a worker that finished step 1 and died during step 2: the job is re-delivered with the run "running".
    async with session_factory()() as db:
        row = (await db.execute(select(PipelineRun).where(PipelineRun.id == uuid.UUID(run["id"])))).scalar_one()
        steps = [dict(s) for s in row.steps]
        steps[0].update(status="succeeded", started_at="2026-01-01T00:00:00+00:00", finished_at="2026-01-01T00:00:01+00:00",
                        attempts=1, items_in=1, items_out=1)
        steps[1].update(status="running", attempts=1)
        row.steps, row.status = steps, "running"
        row.items = [{"id": "carried", "title": "Carried over", "text": "from step one", "data": {"marker": True}}]
        await db.commit()
    await worker.drain()
    done = (await authed.get(f"{API}/runs/{run['id']}")).json()
    assert done["status"] == "succeeded"
    assert done["steps"][0]["started_at"] == "2026-01-01T00:00:00+00:00" and done["steps"][0]["attempts"] == 1, "step 1 was not redone"
    assert done["steps"][1]["status"] == "succeeded"
