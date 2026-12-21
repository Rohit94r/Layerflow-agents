"""AgentCall: everything a primary or sub-agent runner sees while it runs.

    async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]: ...

A runner never touches the network, datasets or connections directly: `call.tool()` goes through the tool
registry (allowlist, timeout, retries, redacted events, audit) after a budget check; `call.model()` goes through
the model gateway (schema validation + repair loop, fallback from writer to fast) after a budget check. Every call
is recorded as an execution event, so the dashboard shows exactly what happened."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, TypeVar

from pydantic import BaseModel

from aentazo.harness.budgets import Budget, BudgetExceeded
from aentazo.harness.manifest import Manifest
from aentazo.platform.flow import FlowItem

T = TypeVar("T", bound=BaseModel)


@dataclass
class AgentCall:
    rctx: Any  # aentazo.platform.runtime.RunContext
    manifest: Manifest  # the definition running now (sub-agent, or the primary for its @self step)
    primary: Manifest  # the primary agent this step belongs to
    config: dict[str, Any]  # primary agent's validated config (client rules) + this step's composition config
    budget: Budget
    shared: dict[str, Any]  # team-level outputs shared between sub-steps (persisted with the run)
    scratch: dict[str, Any]  # transient cache for large blobs (page HTML) within one team execution
    path: str  # "2.1" etc. (step number . sub-step number)
    fallback_used: bool = False
    notes: list[str] = field(default_factory=list)
    _prompts: dict[str, str] = field(default_factory=dict)

    # ---------------------------------------------------------------- context
    @property
    def tenant(self):
        return self.rctx.tenant

    @property
    def persist(self) -> bool:
        return self.rctx.persist

    @property
    def workspace_domain(self) -> str | None:
        return self.rctx.workspace_domain

    @property
    def workspace_name(self) -> str:
        return self.rctx.workspace_name or self.rctx.tenant.name

    def site_url(self) -> str:
        """The client's website: config `site_url`, else the workspace domain."""
        site = str(self.config.get("site_url") or "").strip()
        if not site and self.workspace_domain:
            site = f"https://{self.workspace_domain}"
        return site.rstrip("/")

    def setting(self, key: str, default: Any = None) -> Any:
        v = self.config.get(key)
        return default if v in (None, "", []) else v

    # ---------------------------------------------------------------- events + logs
    async def log(self, message: str, level: str = "info") -> None:
        await self.rctx.log(f"[{self.path} {self.manifest.key}] {message}", level)

    async def emit(self, type: str, message: str, *, level: str = "info", data: dict[str, Any] | None = None) -> None:
        await self.rctx.event(type, message, level=level, data=data)

    def output(self, key: str, value: Any) -> None:
        """A step-level output shown on the run (report markdown, keyword map summary, …)."""
        self.rctx.outputs[key] = value

    async def check_cancel(self) -> None:
        await self.rctx.check_cancel()

    # ---------------------------------------------------------------- tools
    async def tool(self, key: str, summary: Callable[[Any], dict[str, Any]] | None = None, **args: Any) -> Any:
        from aentazo.platform.tools import ToolNotAllowed, invoke

        if key not in (self.rctx.agent.tools or []):
            await self.emit("tool.denied", f"{self.manifest.name} may not use {key}", level="warn",
                            data={"tool": key, "agent": self.manifest.key})
            raise ToolNotAllowed(f"{self.manifest.name} is not allowed to use the tool '{key}' (not in its allowlist)")
        try:
            self.budget.check_tool()
        except BudgetExceeded as exc:
            await self.emit("budget.exceeded", str(exc), level="error", data=exc.data())
            raise
        self.budget.charge_tool()
        return await invoke(self.rctx, key, summary=summary, **args)

    # ---------------------------------------------------------------- model
    async def system_prompt(self, key: str | None = None) -> str:
        """The active system prompt: the workspace's edited version (versioned in prompt_versions) or the file
        baseline in prompts/agents/<key>.md."""
        m = self.manifest
        pkey = f"agents/{key}" if key else m.prompt_key
        if pkey in self._prompts:
            return self._prompts[pkey]
        from aentazo.core.db import session_factory
        from aentazo.services.prompts import get_prompt

        async with session_factory()() as db:
            ref = await get_prompt(db, self.tenant.id, pkey)
        body = ref.body or f"You are the {m.name} agent. {m.description}"
        house = str(self.setting("custom_instructions", "") or "").strip()
        if house:
            body = (f"{body}\n\nCLIENT HOUSE RULES (follow them; if one conflicts with the evidence or safety rules above, those "
                    f"rules win):\n{house[:3000]}")
        if key is None:
            brain = await self._brain_context()
            if brain:
                body = f"{body}\n\n{brain}"
        self._prompts[pkey] = body
        return body

    async def _brain_context(self) -> str:
        """The workspace brain for this agent: WORKSPACE MEMORY (workspace + room + agent scopes) and the skills
        attached to the primary agent. A missing or empty brain never breaks a run."""
        from sqlalchemy.exc import OperationalError, ProgrammingError

        from aentazo.brain.memory import snapshot
        from aentazo.brain.skills import skills_for_agent, skills_prompt_block
        from aentazo.core.db import session_factory

        p = self.primary
        try:
            async with session_factory()() as db:
                memory = await snapshot(db, self.tenant.id, ["workspace", f"room:{p.team}", f"agent:{p.key}"])
                skills = skills_prompt_block(await skills_for_agent(db, self.tenant.id, p.key), cap=6000)
        except (OperationalError, ProgrammingError):
            return ""
        try:
            from aentazo.harness.tools import load_profile
            from aentazo.seo.profile import prompt_block

            business = prompt_block(await load_profile(self.tenant.id))
        except (OperationalError, ProgrammingError):
            business = ""
        return "\n\n".join(x for x in (business, memory, skills) if x)

    async def model(
        self,
        *,
        task: str,
        prompt: str,
        schema: type[T],
        system: str | None = None,
        context: dict[str, Any] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        validate: Callable[[T], list[str]] | None = None,
        role: str | None = None,
    ) -> T:
        """One schema-validated model call. `role` picks a model profile (fast / writer); default is the agent's."""
        from aentazo.queue.jobs import PermanentError

        m = self.manifest
        if not m.uses_model:
            raise PermanentError(f"{m.name} is declared without a model (model: none) and cannot call one")
        system = system or await self.system_prompt()
        limit = int(max_tokens or m.max_tokens)
        estimate = (len(system) + len(prompt)) // 4 + limit
        try:
            self.budget.check_model(estimate)
        except BudgetExceeded as exc:
            await self.emit("budget.exceeded", str(exc), level="error", data=exc.data())
            raise
        tokens_before = self.rctx.model_tokens
        fallbacks_before = self.rctx.model_fallbacks
        if temperature is None:
            from aentazo.harness.bridge import CREATIVITY

            writing = (role or m.model) == "writer"  # extraction / classification steps keep their own precise setting
            temperature = CREATIVITY.get(str(self.setting("creativity", "")), m.temperature) if writing else m.temperature
        if role in ("fast", "writer") and str(self.setting(f"model_{role}", "")).strip():
            role = str(self.setting(f"model_{role}")).strip()  # the client's model for that role
        obj = await self.rctx.generate(task=task, system=system, prompt=prompt, schema=schema, context=context,
                                       temperature=temperature, max_tokens=limit, model=role, validate=validate)
        self.budget.charge_model(self.rctx.model_tokens - tokens_before)
        if self.rctx.model_fallbacks > fallbacks_before:
            self.fallback_used = True
        return obj

    # ---------------------------------------------------------------- approvals
    @property
    def approved(self) -> bool:
        """A human approved this step of the run (the team resumes here after approval)."""
        return bool((self.rctx.step or {}).get("approved"))

    async def gate(self, effect: str, *, pending: int, what: str) -> bool:
        """Call right before an external effect. Returns True when the effect may happen now. Raises
        AwaitingApproval (the run pauses, checkpointed at this sub-step) when the workspace policy wants a human
        decision that has not been given. Test runs (persist=False) never act: they return False."""
        from aentazo.platform.runtime import AwaitingApproval

        if not self.persist:
            self.notes.append(f"Test run: would {what} ({pending} item(s)); nothing was sent")
            return False
        if not self.primary.needs_approval(effect, self.config):
            return True
        from aentazo.platform.autorun import SENDING_EFFECTS, auto_send_on

        if effect in SENDING_EFFECTS and auto_send_on(self.tenant):  # the workspace's single "auto-send" switch
            self.notes.append(f"Auto-send is on: {what} without asking")
            return True
        step = self.rctx.step if self.rctx.step is not None else {}
        granted = list(step.get("approved_effects") or [])
        if effect in granted:
            return True
        if step.get("approved"):
            # One human decision releases one kind of effect: approving the CRM push does not also release the team
            # notification of the same step; that one asks again.
            step["approved_effects"] = [*granted, effect]
            step["approved"] = False
            return True
        raise AwaitingApproval(pending, reason=f"{self.manifest.name} wants to {what} ({pending} item(s)). Review and approve to continue.")

    # ---------------------------------------------------------------- helpers
    async def for_each(self, items: list[FlowItem], fn: Callable[[FlowItem], Awaitable[FlowItem | None]], *, label: str,
                       concurrency: int | None = None) -> list[FlowItem]:
        """Per-item work: one bad item is flagged and kept; the step fails only when every item failed. Budget and
        permission errors stop the whole step at once (they are harness decisions, not data problems).

        `concurrency` > 1 runs that many items at the same time (independent model calls); the output keeps the input
        order. Default: the `parallel_items` setting, else 1 (sequential)."""
        import asyncio

        from aentazo.platform.tools import ToolNotAllowed
        from aentazo.queue.jobs import JobError, PermanentError

        n = max(1, int(concurrency if concurrency is not None else self.setting("parallel_items", 1) or 1))
        results: list[tuple[FlowItem | None, bool]] = [(None, False)] * len(items)
        sem = asyncio.Semaphore(n)

        async def one(i: int, item: FlowItem) -> None:
            async with sem:
                await self.check_cancel()
                await self.rctx.agent_ctx.beat()
                try:
                    results[i] = (await fn(item), False)
                except (BudgetExceeded, ToolNotAllowed):
                    raise
                except (JobError, ValueError) as exc:
                    await self.log(f"{label} failed for '{item.title[:80]}': {str(exc)[:300]}", "warn")
                    self.flag(item, f"{self.manifest.key}_failed")
                    results[i] = (item, True)

        if n == 1:
            for i, item in enumerate(items):
                await one(i, item)
        else:
            try:
                async with asyncio.TaskGroup() as tg:  # a budget / permission stop cancels the siblings too
                    for i, it in enumerate(items):
                        tg.create_task(one(i, it))
            except* (BudgetExceeded, ToolNotAllowed) as eg:
                raise eg.exceptions[0] from None
        out = [r for r, _ in results if r is not None]
        failures = sum(1 for _, failed in results if failed)
        if items and failures == len(items):
            raise PermanentError(f"{label} failed for every item")
        return out

    def flag(self, item: FlowItem, flag: str) -> None:
        if flag not in item.flags:
            item.flags.append(flag)
