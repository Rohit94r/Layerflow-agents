"""Bridge between the agent registry and the platform runtime.

Registered primary agents become agent kinds of the existing platform (`aentazo.platform.catalog.AGENT_KINDS`), so
everything already built around kinds works for them unchanged: config validation and dashboard forms, agent
CRUD + versions + restore, single-agent runs, pipelines, approvals, schedules, the public run API and SSE events.
Their config schema = the manifest's client rules + the standard harness settings (switched-off steps, blocked
tools, approval policy, budgets), so every customisation is validated and versioned like any agent config."""

from __future__ import annotations

from typing import Any

from aentazo.harness.manifest import ALWAYS_GATED, BUDGET_CEILING, GATED_EFFECTS, Manifest
from aentazo.harness.registry import SELF, Registry, get_registry

EFFECT_LABEL = {"publish": "publishing to the website and channels", "crm_push": "sending leads to the CRM",
                "notify": "sending notifications", "code_patch": "opening a code pull request"}
BUDGET_LABEL = {"max_model_calls": "Max model calls per run", "max_tool_calls": "Max tool calls per run",
                "max_tokens": "Max model tokens per run", "max_items": "Max items per run"}


def standard_fields(m: Manifest, reg: Registry) -> list[dict[str, Any]]:
    from aentazo.platform.tools import TOOLS

    own = {f["key"] for f in m.config}
    fields: list[dict[str, Any]] = []
    toggles = [s for s in reg.composition_of(m.key) if s.use != SELF and not s.locked and reg.get(s.use) is not None]
    if "substeps" in m.client_overridable and toggles:
        fields.append({"key": "substeps_off", "label": "Switched-off steps", "type": "multiselect",
                       "options": [{"value": s.use, "label": reg.get(s.use).name} for s in toggles],  # type: ignore[union-attr]
                       "default": [s.use for s in toggles if not s.enabled], "group": "harness",
                       "help": "Steps of this agent's team that should not run in this workspace."})
    tools = reg.tools_for(m.key)
    if "tools_allowlist" in m.client_overridable and tools:
        fields.append({"key": "tools_blocked", "label": "Blocked tools", "type": "multiselect",
                       "options": [{"value": t, "label": TOOLS[t].name if t in TOOLS else t} for t in tools], "default": [],
                       "group": "harness", "help": "Tools this agent may never use here (its allowlist is fixed by the manifest)."})
    if "approval" in m.client_overridable:
        for effect in reg.effects_for(m.key):
            if effect in GATED_EFFECTS and effect not in ALWAYS_GATED:
                fields.append({"key": f"approve_{effect}", "label": f"Ask a human before {EFFECT_LABEL.get(effect, effect)}",
                               "type": "boolean", "default": bool(m.approval.get(effect, True)), "group": "harness"})
    if "budgets" in m.client_overridable:
        for k in ("max_model_calls", "max_tool_calls", "max_tokens", "max_items"):
            if k in own:
                continue
            default = int(getattr(m.budgets, k))
            if k == "max_model_calls" and default == 0:
                continue
            fields.append({"key": k, "label": BUDGET_LABEL[k], "type": "number", "default": default, "min": 1, "max": BUDGET_CEILING[k],
                           "group": "budget"})
    return [f for f in fields if f["key"] not in own]


def config_schema(m: Manifest, reg: Registry) -> list[dict[str, Any]]:
    return [*[dict(f) for f in m.config], *standard_fields(m, reg)]


def harness_kind_infos(info_cls: Any) -> list[Any]:
    """AgentKindInfo entries for every registered primary agent (registered by aentazo.platform.catalog)."""
    from aentazo.platform.tools import KIND_TOOLS

    reg = get_registry()
    out = []
    for m in reg.primaries():
        uses_model = m.uses_model or any((reg.get(s.use) or m).uses_model for s in reg.composition_of(m.key) if s.use != SELF)
        KIND_TOOLS.setdefault(m.key, reg.tools_for(m.key))
        out.append(info_cls(
            kind=m.key, name=m.name, description=m.description, category=m.team, icon="Bot", uses_model=uses_model,
            default_model=m.model if m.model in ("fast", "writer") else ("fast" if uses_model else None),
            inputs="Items from the previous step, or the run input", outputs="Items for the next step (see its contract)",
            config_schema=config_schema(m, reg), harness=True,
        ))
    return out


def is_harness_kind(kind: str) -> bool:
    m = get_registry().get(kind)
    return m is not None and m.is_primary


def harness_runner(kind: str):
    if not is_harness_kind(kind):
        return None
    from aentazo.harness.teams import run_primary

    return run_primary


def prune_config(kind: str, config: dict[str, Any]) -> dict[str, Any]:
    """Drop settings a newer manifest version no longer has, so an old saved config keeps running."""
    from aentazo.platform.catalog import AGENT_KINDS

    info = AGENT_KINDS.get(kind)
    if info is None or not getattr(info, "harness", False):
        return config
    keys = {f["key"] for f in info.config_schema}
    return {k: v for k, v in config.items() if k in keys}
