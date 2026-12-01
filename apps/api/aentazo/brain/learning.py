"""The learning loop: after a run finishes, fails, is approved or is rejected, turn what happened into short lessons
in the workspace memory, so the next run of that agent reads them in its system prompt.

Deterministic first: every lesson is derived from recorded facts (the reviewer's rejection reason, the failed step's
error, the budget the team actually used, model fallbacks). Nothing is invented. Optionally the fast model rephrases
a lesson (setting brain.learning_rephrase, off by default); the facts stay the same.

Lessons are scoped to the agent concerned ("agent:<key>") when it is a registered primary agent, else to the
workspace. Identical lessons are reinforced (uses + 1) instead of duplicated. They are stored as pending (a human
approves them under Memory & skills) unless the workspace turned memory approvals off.

Entry point for the worker (job type "brain_learn"): run_learning(ctx, payload) with
payload = {event: "run_finished" | "run_failed" | "run_rejected" | "run_approved", run_id, reason?, step_index?}."""

from __future__ import annotations

import logging
import re
import uuid
from typing import Any

from pydantic import BaseModel, Field

from aentazo.brain import memory as mem
from aentazo.brain.memory import BrainError
from aentazo.core.agent import AgentContext
from aentazo.core.db import session_factory
from aentazo.models import PipelineRun, Tenant

log = logging.getLogger("aentazo.brain.learning")
EVENTS = ("run_finished", "run_failed", "run_rejected", "run_approved")
BUDGET_PRESSURE = 0.9


class Rephrased(BaseModel):
    lesson: str = Field(min_length=10, max_length=400)


def _scope_for(kind: str | None) -> str:
    from aentazo.harness.registry import get_registry

    m = get_registry().get(str(kind or ""))
    return f"agent:{m.key}" if m is not None and m.is_primary else "workspace"


def _clip(text: str, n: int) -> str:
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    return t if len(t) <= n else t[: n - 1].rstrip() + "…"


def lessons_for(event: str, run: PipelineRun, payload: dict[str, Any]) -> list[tuple[str, str]]:
    """(scope, lesson text) pairs derived only from what the run recorded."""
    steps = list(run.steps or [])
    out: list[tuple[str, str]] = []
    if event == "run_rejected":
        reason = _clip(payload.get("reason") or "", 300)
        idx = payload.get("step_index")
        step = steps[idx] if isinstance(idx, int) and 0 <= idx < len(steps) else next(
            (s for s in steps if s.get("status") == "failed"), {})
        if reason:
            name = step.get("agent_name") or "the agent"
            out.append((_scope_for(step.get("kind")), f"Reviewers rejected {name} output because: {reason}"))
        return out
    if event == "run_failed":
        step = next((s for s in steps if s.get("status") == "failed"), None)
        if step is None:
            return out
        name, error = step.get("agent_name") or "a step", str(step.get("error") or "")
        scope = _scope_for(step.get("kind"))
        low = error.lower()
        if "budget exceeded" in low:
            m = re.search(r"budget exceeded in .*?: (max_[a-z_]+) limit (\d+)", low)
            what = m.group(1) if m else "a budget"
            out.append((scope, f"{name} stopped at its {what} limit; raise {what} in its settings or give it fewer items per run"))
        elif "timed out" in low:
            out.append((scope, f"{name} timed out; give it fewer items per run or a longer timeout in its settings"))
        elif "not allowed to use the tool" in low:
            out.append((scope, f"{name} needed a tool that is blocked for it here: {_clip(error, 160)}"))
        elif "model unavailable" in low or "circuit is open" in low:
            out.append(("workspace", "Runs failed because the model endpoint was unavailable; check that Ollama is running and the models are pulled"))
        elif error:
            out.append((scope, f"{name} failed with: {_clip(error, 220)}"))
        return out
    if event == "run_finished":
        for s in steps:
            name, scope = s.get("agent_name") or "an agent", _scope_for(s.get("kind"))
            budget = s.get("budget") or {}
            limits, used = budget.get("limits") or {}, budget.get("used") or {}
            for used_key, limit_key in (("tool_calls", "max_tool_calls"), ("model_calls", "max_model_calls"), ("tokens", "max_tokens")):
                lim, u = limits.get(limit_key), used.get(used_key)
                if isinstance(lim, int | float) and lim > 0 and isinstance(u, int | float) and u >= BUDGET_PRESSURE * lim:
                    out.append((scope, f"{name} used {int(u)} of its {int(lim)} {limit_key.removeprefix('max_').replace('_', ' ')} budget; "
                                       f"raise {limit_key} before adding more items"))
            subs = s.get("substeps") or []
            if any("fast model was used" in str(r.get("note") or "") for r in subs):
                out.append((scope, f"{name} fell back to the fast model because the writer was unavailable; review its output and keep "
                                   "the writer model loaded"))
        return out
    return out


async def _rephrase(ctx: AgentContext, lesson: str) -> str:
    from aentazo.core.agent import structured
    from aentazo.platform.runtime import resolve_model

    try:
        obj, _ = await structured(ctx, agent="brain.learning", task="brain_lesson", system=(
            "Rewrite the lesson as one short, actionable sentence for the agent that will read it. Keep every number, name and "
            "setting exactly as given. Do not add facts."), prompt=f"LESSON:\n{lesson}", schema=Rephrased, context={"lesson": lesson},
            overrides={"model": resolve_model("fast", ctx.tenant.settings), "temperature": 0.1, "max_tokens": 200})
    except Exception as exc:  # rephrasing is optional: the deterministic text stays
        log.info("lesson rephrase skipped: %s", exc)
        return lesson
    numbers = set(re.findall(r"\d+", lesson))
    return obj.lesson if numbers <= set(re.findall(r"\d+", obj.lesson)) else lesson


async def run_learning(ctx: AgentContext, payload: dict[str, Any]) -> dict[str, Any]:
    event = str(payload.get("event") or "")
    if event not in EVENTS:
        return {"skipped": f"unknown event '{event}'"}
    try:
        run_id = uuid.UUID(str(payload.get("run_id")))
    except ValueError:
        return {"skipped": "no run id"}
    async with session_factory()() as db:
        run = await db.get(PipelineRun, run_id)
        tenant = await db.get(Tenant, run.tenant_id) if run is not None else None
        if run is None or tenant is None:
            return {"skipped": "run deleted"}
        settings = mem.brain_settings(tenant.settings)
        if not settings["learning_enabled"]:
            return {"skipped": "learning is switched off for this workspace"}
        found = lessons_for(event, run, payload)
        added = reinforced = 0
        skipped: list[str] = []
        for scope, text in found:
            lesson = await _rephrase(ctx, text) if settings.get("learning_rephrase") else text
            try:
                _row, created = await mem.add(db, tenant.id, text=_clip(lesson, mem.MAX_TEXT), scope=scope, kind="lesson", source="learning",
                                              source_ref=f"run:{run.id}", tenant_settings=tenant.settings)
            except BrainError as exc:
                skipped.append(f"{scope}: {exc.message}")
                continue
            if created:
                added += 1
            else:
                reinforced += 1
        await db.commit()
    return {"event": event, "lessons_added": added, "lessons_reinforced": reinforced, "skipped": skipped}


async def enqueue_learning(db, tenant_id: uuid.UUID, run_id: uuid.UUID, event: str, **extra: Any) -> None:
    """Queue the learning job in the caller's transaction (the caller commits). Never raises."""
    from aentazo.queue.jobs import enqueue

    async def _queue() -> None:
        await enqueue(db, tenant_id=tenant_id, type="brain_learn", payload={"event": event, "run_id": str(run_id), **extra},
                      dedupe_key=f"learn:{run_id}:{event}")

    try:
        if db.get_bind().dialect.name == "postgresql":
            # A savepoint, so a failed insert rolls back only itself and the caller's commit still succeeds.
            async with db.begin_nested():
                await _queue()
        else:  # SQLite (offline mode / tests): its driver's SAVEPOINT handling is unreliable
            await _queue()
    except Exception as exc:  # learning must never block a human decision or a run
        log.warning("could not queue learning for run %s: %s", run_id, exc)


async def enqueue_learning_now(tenant_id: uuid.UUID, run_id: uuid.UUID, event: str, **extra: Any) -> None:
    """Queue the learning job in its own short transaction (used by the runtime at the end of a run)."""
    try:
        async with session_factory()() as db:
            tenant = await db.get(Tenant, tenant_id)
            if tenant is None or not mem.brain_settings(tenant.settings)["learning_enabled"]:
                return
            await enqueue_learning(db, tenant_id, run_id, event, **extra)
            await db.commit()
    except Exception as exc:
        log.warning("could not queue learning for run %s: %s", run_id, exc)
