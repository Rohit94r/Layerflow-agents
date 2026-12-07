"""The team runner with synthetic agents (a temporary registry): nested sub-step rows in order, switched-off steps,
skip policy, shared budget enforced before the call, tool denial logged, approval pause + exact resume (earlier
steps are not redone, items kept), output contract violations flagged."""

from __future__ import annotations

import json
import uuid

import pytest
from sqlalchemy import select

from aentazo.harness.budgets import BudgetExceeded
from aentazo.harness.registry import Registry
from aentazo.harness.teams import run_primary
from aentazo.core.agent import AgentContext, TenantSnapshot
from aentazo.core.db import session_factory
from aentazo.models import ExecutionEvent
from aentazo.platform.flow import FlowItem
from aentazo.platform.runtime import AwaitingApproval, RunContext, StepAgent
from aentazo.platform.tools import ToolNotAllowed
from aentazo.providers.registry import get_provider
from tests.harness import dummy_runners as dummy

R = "tests.harness.dummy_runners"


def _sub(key: str, runner: str, *, tools: list[str] | None = None, model: str = "none", effect: str = "none", extra: str = "") -> str:
    lines = [f"key: {key}", f"name: {key.replace('_', ' ').title()}", "team: t", "kind: subagent", "group: collect",
             f"description: test sub-agent {key}", f"runner: {R}.{runner}", "contract: packages/contracts/schemas/agents/none.json",
             f"model: {model}", f"tools_allowlist: {json.dumps(tools or [])}", f"effect: {effect}", "version: 1.0.0"]
    if model != "none":
        lines.append(f"prompts: {{system: prompts/agents/{key}.md}}")
    return "\n".join(lines) + ("\n" + extra if extra else "") + "\n"


def _primary(key: str, *, runner: str | None, extra: str = "") -> str:
    lines = [f"key: {key}", f"name: {key.replace('_', ' ').title()}", "team: t", "kind: primary", f"description: test primary {key}",
             "contract: packages/contracts/schemas/agents/none.json", "model: none", "tools_allowlist: []",
             "client_overridable: [substeps, budgets, approval, tools_allowlist]", "version: 1.0.0"]
    if runner:
        lines.append(f"runner: {R}.{runner}")
    return "\n".join(lines) + ("\n" + extra if extra else "") + "\n"


TEAM = """key: t
name: Test Room
agents: [t_lead, t_tools, t_deny, t_gate_lead, t_contract, t_two]
compositions:
  t_lead: [t_collect, {use: t_think, enabled: false}, {use: t_boom, on_error: skip}, "@self"]
  t_tools: [t_double]
  t_deny: [t_forbidden]
  t_gate_lead: [t_collect, t_gate, "@self"]
  t_contract: [t_badc]
  t_two: [t_gate, t_notify]
"""


@pytest.fixture
def reg(tmp_path, monkeypatch):
    (tmp_path / "agents").mkdir()
    (tmp_path / "subagents").mkdir()
    (tmp_path / "teams").mkdir()
    contract = tmp_path / "contract.json"
    contract.write_text(json.dumps({"input": {}, "output": {"type": "object", "required": ["ok"]}}), encoding="utf-8")
    subs = {
        "t_collect": _sub("t_collect", "collect", tools=["content.list"]),
        "t_think": _sub("t_think", "think", model="fast"),
        "t_boom": _sub("t_boom", "boom"),
        "t_double": _sub("t_double", "double_tool", tools=["content.list"]),
        "t_forbidden": _sub("t_forbidden", "forbidden"),
        "t_gate": _sub("t_gate", "gate", effect="publish"),
        "t_notify": _sub("t_notify", "gate_notify", effect="notify"),
        "t_badc": _sub("t_badc", "bad_contract").replace("packages/contracts/schemas/agents/none.json", contract.as_posix()),
    }
    for k, text in subs.items():
        (tmp_path / "subagents" / f"{k}.yaml").write_text(text, encoding="utf-8")
    prims = {
        "t_lead": _primary("t_lead", runner="lead"),
        "t_tools": _primary("t_tools", runner=None, extra="budgets: {max_tool_calls: 1}"),
        "t_deny": _primary("t_deny", runner=None),
        "t_gate_lead": _primary("t_gate_lead", runner="lead"),
        "t_contract": _primary("t_contract", runner=None),
        "t_two": _primary("t_two", runner=None),
    }
    for k, text in prims.items():
        (tmp_path / "agents" / f"{k}.yaml").write_text(text, encoding="utf-8")
    (tmp_path / "teams" / "t.yaml").write_text(TEAM, encoding="utf-8")
    registry = Registry(tmp_path).load()
    assert registry.problems == [], registry.problems
    assert registry.check_runners() == []
    monkeypatch.setattr("aentazo.harness.teams.get_registry", lambda: registry)
    dummy.CALLS.clear()
    return registry


def _rctx(tenant, reg: Registry, kind: str, *, persist: bool, step: dict, run_id: uuid.UUID | None = None) -> RunContext:
    from tests.conftest import make_fetcher

    return RunContext(
        agent_ctx=AgentContext(tenant=TenantSnapshot.of(tenant), provider=get_provider(), fetcher=make_fetcher()),
        agent=StepAgent(id=str(uuid.uuid4()), name=kind.replace("_", " ").title(), kind=kind, model="fast", tools=reg.tools_for(kind),
                        limits={}),
        persist=persist, run_id=run_id, step=step, step_no=2, workspace_name=tenant.name,
    )


async def _events(run_id: uuid.UUID) -> list[ExecutionEvent]:
    async with session_factory()() as db:
        return list((await db.execute(select(ExecutionEvent).where(ExecutionEvent.run_id == run_id).order_by(ExecutionEvent.id))).scalars())


async def test_nested_rows_order_switched_off_and_skip_policy(tenant, reg):
    step: dict = {}
    rctx = _rctx(tenant, reg, "t_lead", persist=False, step=step)
    out = await run_primary(rctx, {}, [FlowItem(title="seed")])
    rows = step["substeps"]
    assert [r["path"] for r in rows] == ["2.1", "2.2", "2.3", "2.4"]
    assert [r["status"] for r in rows] == ["succeeded", "off", "failed", "succeeded"]
    assert rows[2]["error"] == "boom" and "skipped" in rows[2]["note"]
    assert dummy.CALLS == ["t_collect", "t_boom", "t_lead"]
    assert [o.data.get("lead_saw") for o in out] == [2, 2]
    assert step["budget"]["used"]["tool_calls"] == 1
    assert rctx.agent.kind == "t_lead", "the lead identity is restored after the team"


async def test_client_can_switch_a_step_on(tenant, reg):
    step: dict = {}
    out = await run_primary(_rctx(tenant, reg, "t_lead", persist=False, step=step), {"substeps_off": []}, [FlowItem(title="seed")])
    assert step["substeps"][1]["status"] == "succeeded" and step["substeps"][1]["model_calls"] == 1
    assert all(o.data.get("category") == "Beta" for o in out)


async def test_budget_is_enforced_before_the_call_and_logged(tenant, reg):
    run_id = uuid.uuid4()
    step: dict = {}
    with pytest.raises(BudgetExceeded):
        await run_primary(_rctx(tenant, reg, "t_tools", persist=True, step=step, run_id=run_id), {}, [])
    assert step["substeps"][0]["status"] == "failed"
    types = [e.type for e in await _events(run_id)]
    assert "budget.exceeded" in types and types.count("tool.called") == 1, "the second call was refused before it happened"


async def test_tool_outside_the_allowlist_is_denied_and_logged(tenant, reg):
    run_id = uuid.uuid4()
    with pytest.raises(ToolNotAllowed):
        await run_primary(_rctx(tenant, reg, "t_deny", persist=True, step={}, run_id=run_id), {}, [])
    events = await _events(run_id)
    denied = [e for e in events if e.type == "tool.denied"]
    assert denied and denied[0].data["tool"] == "web.fetch" and denied[0].data.get("substep") == "2.1"
    assert not any(e.type == "tool.called" for e in events)


async def test_approval_pauses_then_resumes_exactly_where_it_stopped(tenant, reg):
    run_id = uuid.uuid4()
    step: dict = {}
    with pytest.raises(AwaitingApproval):
        await run_primary(_rctx(tenant, reg, "t_gate_lead", persist=True, step=step, run_id=run_id), {}, [FlowItem(title="draft")])
    assert dummy.CALLS == ["t_collect", "t_gate"]
    assert step["team"]["next"] == 1 and step["team"]["awaiting"] == "t_gate" and len(step["team"]["items"]) == 2
    assert step["substeps"][1]["status"] == "awaiting_approval"
    assert "approval.requested" in [e.type for e in await _events(run_id)]

    dummy.CALLS.clear()
    step["approved"] = True
    out = await run_primary(_rctx(tenant, reg, "t_gate_lead", persist=True, step=step, run_id=run_id), {}, [FlowItem(title="draft")])
    assert dummy.CALLS == ["t_gate", "t_gate_lead"], "finished steps are not redone after approval"
    assert len(out) == 2 and all(o.data.get("published") is True and o.data.get("lead_saw") == 2 for o in out)
    assert step["team"]["done"] is True and step["substeps"][1]["status"] == "succeeded"


async def test_each_external_effect_needs_its_own_approval(tenant, reg):
    """Approving the publish does not also release the notification of the same step: it asks again."""
    run_id = uuid.uuid4()
    step: dict = {}
    items = [FlowItem(title="draft")]
    with pytest.raises(AwaitingApproval):
        await run_primary(_rctx(tenant, reg, "t_two", persist=True, step=step, run_id=run_id), {}, items)
    assert step["team"]["awaiting"] == "t_gate"
    step["approved"] = True
    with pytest.raises(AwaitingApproval):
        await run_primary(_rctx(tenant, reg, "t_two", persist=True, step=step, run_id=run_id), {}, items)
    assert step["team"]["awaiting"] == "t_notify" and step["approved_effects"] == ["publish"]
    assert step["team"]["items"][0]["data"].get("published") is True
    step["approved"] = True
    out = await run_primary(_rctx(tenant, reg, "t_two", persist=True, step=step, run_id=run_id), {}, items)
    assert out[0].data.get("published") is True and out[0].data.get("notified") is True
    assert step["approved_effects"] == ["publish", "notify"]


async def test_test_runs_never_act_on_gated_effects(tenant, reg):
    out = await run_primary(_rctx(tenant, reg, "t_gate_lead", persist=False, step={}), {}, [FlowItem(title="draft")])
    assert not any(o.data.get("published") for o in out)


async def test_output_contract_violations_are_flagged_not_fatal(tenant, reg):
    run_id = uuid.uuid4()
    out = await run_primary(_rctx(tenant, reg, "t_contract", persist=True, step={}, run_id=run_id), {}, [])
    assert out and "contract_violation" in out[0].flags
    assert "contract.violation" in [e.type for e in await _events(run_id)]
