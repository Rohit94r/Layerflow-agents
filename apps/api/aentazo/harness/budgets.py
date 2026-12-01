"""Budgets: hard limits on model calls, tokens, tool calls and items for one primary agent step (shared by every
sub-agent in its team) and for each sub-agent inside it. A call that WOULD exceed a limit is refused before it
happens, with a `budget.exceeded` event; nothing is silently truncated."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from aentazo.harness.manifest import BUDGET_CEILING, BUDGET_KEYS
from aentazo.queue.jobs import PermanentError


class BudgetExceeded(PermanentError):
    def __init__(self, label: str, what: str, limit: int, used: int, needed: int) -> None:
        super().__init__(f"Budget exceeded in {label}: {what} limit {limit}, used {used}, this call needs {needed}")
        self.label = label
        self.what = what
        self.limit = limit
        self.used = used
        self.needed = needed

    def data(self) -> dict[str, Any]:
        return {"scope": self.label, "budget": self.what, "limit": self.limit, "used": self.used, "needed": self.needed}


def clamp_budgets(base: dict[str, int], overrides: dict[str, Any] | None) -> dict[str, int]:
    """Manifest budgets + client overrides (numbers only), never above the hard ceiling."""
    out = dict(base)
    for k in BUDGET_KEYS:
        v = (overrides or {}).get(k)
        if isinstance(v, int | float) and not isinstance(v, bool) and v > 0:
            out[k] = int(v)
        out[k] = min(int(out.get(k, 0)), BUDGET_CEILING[k])
    return out


@dataclass
class Budget:
    limits: dict[str, int]
    label: str
    parent: Budget | None = None
    model_calls: int = 0
    tokens: int = 0
    tool_calls: int = 0
    children: list[Budget] = field(default_factory=list)

    def child(self, limits: dict[str, int], label: str) -> Budget:
        b = Budget(limits=dict(limits), label=label, parent=self)
        self.children.append(b)
        return b

    def _chain(self) -> list[Budget]:
        out, b = [], self
        while b is not None:
            out.append(b)
            b = b.parent
        return out

    def check_model(self, estimated_tokens: int) -> None:
        for b in self._chain():
            if b.model_calls + 1 > b.limits.get("max_model_calls", 0):
                raise BudgetExceeded(b.label, "max_model_calls", b.limits.get("max_model_calls", 0), b.model_calls, 1)
            limit = b.limits.get("max_tokens", 0)
            if b.tokens + estimated_tokens > limit:
                raise BudgetExceeded(b.label, "max_tokens", limit, b.tokens, estimated_tokens)

    def charge_model(self, tokens: int) -> None:
        for b in self._chain():
            b.model_calls += 1
            b.tokens += max(0, int(tokens))

    def check_tool(self) -> None:
        for b in self._chain():
            if b.tool_calls + 1 > b.limits.get("max_tool_calls", 0):
                raise BudgetExceeded(b.label, "max_tool_calls", b.limits.get("max_tool_calls", 0), b.tool_calls, 1)

    def charge_tool(self) -> None:
        for b in self._chain():
            b.tool_calls += 1

    def max_items(self) -> int:
        return min(b.limits.get("max_items", 0) or 10**9 for b in self._chain())

    def snapshot(self) -> dict[str, Any]:
        return {"limits": dict(self.limits), "used": {"model_calls": self.model_calls, "tokens": self.tokens, "tool_calls": self.tool_calls}}
