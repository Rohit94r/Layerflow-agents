"""Team runner: executes one primary agent as its team of sub-agent steps.

A pipeline step whose agent kind is a registered primary agent runs here instead of a legacy engine:

  1. the composition (config/teams/<team>.yaml) minus the steps the client switched off (`substeps_off`);
  2. one shared budget for the whole team (manifest + client overrides, clamped) and a child budget per sub-agent;
  3. per sub-step: allowlisted tools only, the sub-agent's model role, retry on retryable errors, then the
     failure policy (`skip` keeps going with the same items, `stop` fails the team);
  4. a gated external effect (publish, CRM push, notification, code patch) pauses the run for approval unless the
     client turned that approval off (code patches are always approved by a human);
  5. after every sub-step a checkpoint (next step, items, shared outputs) is written into the run, so an approval
     resume or a worker crash continues where the team stopped instead of redoing finished work.

Every sub-step is a nested row on the run step (`substeps`: 2.1, 2.2, …) and emits substep.started / finished /
failed / skipped events; every tool and model call inside it carries the sub-step in its event data."""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any

from aentazo.harness.budgets import Budget, BudgetExceeded, clamp_budgets
from aentazo.harness.context import AgentCall
from aentazo.harness.contracts import check_output
from aentazo.harness.manifest import BUDGET_KEYS, Manifest
from aentazo.harness.registry import SELF, get_registry, resolve_runner
from aentazo.platform.flow import FlowItem
from aentazo.queue.jobs import PermanentError, RetryableError

EFFECT_VERB = {"publish": "publish to your website/channels", "crm_push": "send leads to your CRM", "notify": "send notifications",
               "code_patch": "open a code pull request"}
MAX_SHARED_BYTES = 250_000


def iso_now() -> str:
    from aentazo.core.db import utcnow

    return utcnow().isoformat()


def error_class(exc: BaseException) -> str | None:
    """Map an exception to a retry class (manifest `retry.retryable`)."""
    from aentazo.core.agent import AgentOutputError
    from aentazo.platform.connections import DeliveryError
    from aentazo.services.fetcher import FetchError

    if isinstance(exc, TimeoutError | asyncio.TimeoutError):
        return "timeout"
    if isinstance(exc, FetchError):
        return exc.kind if exc.kind in ("network", "rate_limited") else ("timeout" if exc.kind == "timeout" else None)
    if isinstance(exc, DeliveryError):
        return "network" if exc.retryable else None
    if isinstance(exc, AgentOutputError):
        return None
    if isinstance(exc, RetryableError):
        return "model_unavailable" if "model" in str(exc).lower() else "network"
    return None


def model_for(m: Manifest, primary: Manifest, agent_model: str | None) -> str:
    """The model alias a step calls: the client's model override applies to steps that share the primary agent's
    role; vision/embed roles map to the instance's configured models."""
    from aentazo.core.config import get_settings

    s = get_settings()
    if m.model == "vision":
        return s.model_vision or "fast"
    if m.model == "embed":
        return s.model_embed
    if m.model == "none":
        return "fast"
    if agent_model and m.model == primary.model:
        return agent_model
    return m.model


def _jsonable(value: dict[str, Any]) -> dict[str, Any]:
    try:
        text = json.dumps(value, default=str, ensure_ascii=False)
    except (TypeError, ValueError):
        return {}
    if len(text) > MAX_SHARED_BYTES:
        return {"_truncated": True, "keys": sorted(value)[:50]}
    return json.loads(text)


def plan_for(primary: Manifest, cfg: dict[str, Any]) -> list[tuple[Any, Manifest, bool]]:
    """(StepSpec, manifest, enabled) for every composition step."""
    reg = get_registry()
    overridable = "substeps" in primary.client_overridable
    off = set(cfg.get("substeps_off") or []) if overridable else set()
    client_chose = overridable and "substeps_off" in cfg
    plan = []
    for s in reg.composition_of(primary.key):
        m = primary if s.use == SELF else reg.get(s.use)
        if m is None:
            continue
        if s.use == SELF or s.locked:
            enabled = True
        elif client_chose:
            enabled = s.use not in off
        else:
            enabled = s.enabled
        plan.append((s, m, enabled))
    return plan


def _row(path: str, s: Any, m: Manifest, primary: Manifest, enabled: bool) -> dict[str, Any]:
    is_self = s.use == SELF
    return {
        "path": path, "key": m.key, "name": s.label or (f"{m.name} (lead)" if is_self else m.name), "doing": m.doing,
        "group": "lead" if is_self else (m.group or ""), "effect": m.effect, "self": is_self,
        "status": "pending" if enabled else "off", "started_at": None, "finished_at": None, "duration_ms": None,
        "items_in": 0, "items_out": 0, "tool_calls": 0, "model_calls": 0, "tokens": 0, "attempts": 0, "error": None, "note": None,
        "avatar": m.avatar.as_dict(),
    }


async def run_primary(rctx, cfg: dict[str, Any], items: list[FlowItem]) -> list[FlowItem]:
    """Kind runner for every registered primary agent (wired in aentazo.platform.runtime.kind_runner)."""
    from aentazo.platform.runtime import AwaitingApproval, RunCancelled, StepAgent
    from aentazo.platform.tools import ToolNotAllowed

    reg = get_registry()
    primary = reg.get(rctx.agent.kind)
    if primary is None or not primary.is_primary:
        raise PermanentError(f"'{rctx.agent.kind}' is not a registered primary agent")
    plan = plan_for(primary, cfg)
    if not plan:
        raise PermanentError(f"{primary.name} has no steps (check config/teams/{primary.team}.yaml)")

    overrides = {k: cfg.get(k) for k in BUDGET_KEYS if k in cfg} if "budgets" in primary.client_overridable else None
    team_budget = Budget(limits=clamp_budgets(primary.budgets.as_dict(), overrides), label=primary.name)
    step: dict[str, Any] = rctx.step if rctx.step is not None else {}
    step_no = int(getattr(rctx, "step_no", 1) or 1)

    # Checkpoint from an approval pause or an interrupted worker: continue at the saved sub-step.
    state = step.get("team") if isinstance(step.get("team"), dict) else None
    start, current, shared = 0, list(items), {}
    resumed = bool(state and state.get("agent") == primary.key and state.get("next") is not None)
    if resumed:
        start = int(state["next"])
        current = [FlowItem.from_dict(d) for d in state.get("items") or []]
        shared = dict(state.get("shared") or {})
        for k, v in (state.get("budget_used") or {}).items():
            if k in ("model_calls", "tokens", "tool_calls"):
                setattr(team_budget, k, int(v or 0))
    rows = step.get("substeps")
    if not resumed or not isinstance(rows, list) or len(rows) != len(plan):
        rows = [_row(f"{step_no}.{j + 1}", s, m, primary, on) for j, (s, m, on) in enumerate(plan)]
        step["substeps"] = rows
    if resumed:
        await rctx.log(f"Continuing {primary.name} at step {rows[start]['path'] if start < len(rows) else 'end'} "
                       f"({'approved' if step.get('approved') else 'resumed'})")

    cap = team_budget.max_items()
    if len(current) > cap and start == 0:
        await rctx.event("budget.items_capped", f"{primary.name}: {len(current)} items in, budget allows {cap}; the first {cap} are "
                         f"processed and the rest wait for the next run", level="warn",
                         data={"items_in": len(current), "max_items": cap})
        current = current[:cap]

    async def persist() -> None:
        step["budget"] = team_budget.snapshot()
        if rctx.on_log is not None:
            await rctx.on_log()

    def checkpoint(next_index: int | None, awaiting: str | None = None) -> None:
        step["team"] = {"agent": primary.key, "next": next_index, "items": [it.state() for it in current] if next_index is not None else [],
                        "shared": _jsonable(shared), "awaiting": awaiting,
                        "budget_used": {"model_calls": team_budget.model_calls, "tokens": team_budget.tokens,
                                        "tool_calls": team_budget.tool_calls}}

    lead = rctx.agent
    allowed_team = set(reg.tools_for(primary.key))
    blocked = set(cfg.get("tools_blocked") or []) if "tools_allowlist" in primary.client_overridable else set()
    scratch: dict[str, Any] = {}

    try:
        for j in range(start, len(plan)):
            s, m, enabled = plan[j]
            row = rows[j]
            if not enabled:
                if row.get("status") != "off":
                    row["status"] = "off"
                if not resumed:
                    await rctx.event("substep.skipped", f"{row['path']} {m.name}: switched off for this workspace",
                                     data={"reason": "switched_off"})
                continue
            await rctx.check_cancel()

            # ---- this sub-step's identity, tools, model and budget
            # (approval gates for external effects are raised by the runner through `call.gate()`, only when there
            # is something real to publish / push / patch; the checkpoint below makes the resume exact)
            tools = [t for t in m.tools_allowlist if t in allowed_team and t not in blocked]
            sub_budget = team_budget if m is primary else team_budget.child(m.budgets.as_dict(), f"{primary.name} › {m.name}")
            role_model = str(cfg.get(f"model_{m.model}") or "").strip() if m.model in ("fast", "writer") else None
            rctx.agent = StepAgent(id=lead.id, name=lead.name, kind=m.key, model=role_model or model_for(m, primary, lead.model),
                                   tools=tools, limits=lead.limits)
            rctx.substep = {"path": row["path"], "key": m.key, "name": m.name}
            call = AgentCall(rctx=rctx, manifest=m, primary=primary, config={**cfg, **s.config}, budget=sub_budget, shared=shared,
                             scratch=scratch, path=row["path"])
            policy = s.on_error or m.on_error
            runner = resolve_runner(m.runner) if m.runner else None
            if runner is None:
                raise PermanentError(f"{m.name} has no runner")

            before = (rctx.tool_calls, rctx.model_calls, rctx.model_tokens)
            t0 = time.perf_counter()
            row.update(status="running", started_at=iso_now(), finished_at=None, items_in=len(current), error=None, note=None)
            await persist()
            await rctx.event("substep.started", f"{row['path']} {m.name}: {m.doing}", data={"items": len(current), "doing": m.doing})

            out: list[FlowItem] | None = None
            failure: str | None = None
            attempt = 0
            while True:
                attempt += 1
                row["attempts"] = attempt
                try:
                    if m is primary:
                        out = await runner(call, list(current))
                    else:
                        # A sub-agent keeps to its own time budget, so one slow model call cannot use up the whole
                        # step: on timeout its on_error policy decides (skip = the team continues with the same items).
                        limit_s = max(1, int(m.budgets.timeout_s or 600))
                        try:
                            out = await asyncio.wait_for(runner(call, list(current)), timeout=limit_s)
                        except TimeoutError as exc:
                            raise TimeoutError(f"{m.name} took longer than its {limit_s}s budget") from exc
                    break
                except AwaitingApproval as exc:
                    checkpoint(j, awaiting=m.key)
                    row.update(status="awaiting_approval", note=(exc.reason or "Waiting for approval")[:300])
                    await persist()
                    await rctx.event("approval.requested", f"{row['path']} {m.name}: {exc.reason or 'waiting for approval'}",
                                     level="warn", data={"effect": m.effect, "items": exc.pending})
                    raise
                except (RunCancelled, BudgetExceeded, ToolNotAllowed) as exc:
                    row.update(status="failed" if not isinstance(exc, RunCancelled) else "skipped", error=str(exc)[:500],
                               finished_at=iso_now())
                    await persist()
                    raise
                except Exception as exc:  # the policy decides; nothing escapes unrecorded
                    cls = error_class(exc)
                    msg = (str(exc) or exc.__class__.__name__)[:500]
                    if cls and cls in m.retry.retryable and attempt < m.retry.attempts:
                        await rctx.event("substep.retrying", f"{row['path']} {m.name}: {cls} error, retry {attempt}/{m.retry.attempts - 1}",
                                         level="warn", data={"error": msg[:300], "class": cls, "attempt": attempt})
                        await asyncio.sleep(m.retry.backoff_s * attempt)
                        continue
                    failure = msg
                    break

            ms = int((time.perf_counter() - t0) * 1000)
            row.update(finished_at=iso_now(), duration_ms=ms, tool_calls=rctx.tool_calls - before[0], model_calls=rctx.model_calls - before[1],
                       tokens=rctx.model_tokens - before[2])
            if failure is not None:
                row.update(status="failed", error=failure, items_out=len(current))
                await rctx.event("substep.failed", f"{row['path']} {m.name}: {failure[:300]}", level="error",
                                 data={"error": failure[:500], "policy": policy})
                if policy == "skip":
                    row["note"] = "Failed and skipped (the team continued with the same items)"
                    checkpoint(j + 1)
                    await persist()
                    continue
                checkpoint(j)
                await persist()
                raise PermanentError(f"{row['path']} {m.name} failed: {failure[:300]}")

            out = list(out or [])
            violations = check_output(m, out)
            if violations:
                await rctx.event("contract.violation", f"{row['path']} {m.name}: output does not match its contract ({violations[0][:160]})",
                                 level="warn", data={"violations": violations[:10]})
                for it in out:
                    if "contract_violation" not in it.flags:
                        it.flags.append("contract_violation")
            if call.fallback_used:
                for it in out:
                    it.data["model_fallback"] = True
                    if "model_fallback" not in it.flags:
                        it.flags.append("model_fallback")
                row["note"] = "Writer model unavailable: the fast model was used and the output is flagged for review"
            elif call.notes:
                row["note"] = call.notes[-1][:300]
            row.update(status="succeeded", items_out=len(out))
            current = out
            checkpoint(j + 1)
            await persist()
            await rctx.event("substep.finished", f"{row['path']} {m.name}: {len(out)} item(s) in {ms} ms",
                             data={"items_in": row["items_in"], "items_out": len(out), "duration_ms": ms, "tool_calls": row["tool_calls"],
                                   "model_calls": row["model_calls"]})
    finally:
        rctx.agent = lead
        rctx.substep = None

    checkpoint(None)
    step["team"]["done"] = True
    step["team"]["shared"] = _jsonable(shared)
    await persist()
    return current
