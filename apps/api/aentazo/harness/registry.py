"""Agent registry: discovers every manifest in config/agents (primary) and config/subagents (sub-agents) plus the
team files in config/teams, validates them and their cross-references, and serves them to the runtime, the API
and the dashboard. Nothing here counts agents: adding agent #41 is a manifest + runner + contract + test.

Team file (config/teams/<team>.yaml):

    key: seo
    name: SEO Room
    order: 1
    agents: [site_auditor, keyword_locale, ...]        # primary agents in this room, in display order
    compositions:                                     # the sub-agent steps of each primary agent
      keyword_locale:
        - keyword_expand
        - {use: competitor_terms, enabled: false, on_error: skip}
        - "@self"                                     # the primary agent's own runner (aggregation)
    workflows:                                        # installed as pipelines when a workspace activates the team
      - {key: seo_content_team, name: SEO Content Team, steps: [keyword_locale, ..., approval, ...]}
"""

from __future__ import annotations

import importlib
import logging
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from aentazo.harness.manifest import ON_ERROR, Manifest, ManifestError, load_manifest

log = logging.getLogger("aentazo.registry")
SELF = "@self"
APPROVAL = "approval"


@dataclass(frozen=True, eq=False)
class StepSpec:
    use: str  # sub-agent key, or "@self" for the primary agent's own runner
    enabled: bool = True
    on_error: str | None = None
    label: str | None = None
    config: dict[str, Any] = field(default_factory=dict)
    locked: bool = False  # a locked step cannot be switched off by the client (e.g. the quality checks)

    def out(self) -> dict[str, Any]:
        return {"use": self.use, "enabled": self.enabled, "on_error": self.on_error, "label": self.label, "config": dict(self.config),
                "locked": self.locked}


@dataclass(frozen=True, eq=False)
class Workflow:
    key: str
    name: str
    description: str
    trigger: str
    every_minutes: int | None
    require_approval: bool
    steps: tuple[dict[str, Any], ...]
    # The workflow the room's Autopilot switch runs when the client does not pick workflows (e.g. SEO Autopilot).
    autopilot: bool = False
    # Names of older workflows this one replaces: installing it switches their schedules off (no double runs).
    replaces: tuple[str, ...] = ()

    def out(self) -> dict[str, Any]:
        return {"key": self.key, "name": self.name, "description": self.description, "trigger": self.trigger,
                "every_minutes": self.every_minutes, "require_approval": self.require_approval, "autopilot": self.autopilot,
                "steps": [dict(s) for s in self.steps]}


@dataclass(frozen=True, eq=False)
class Team:
    key: str
    name: str
    order: int
    tagline: str
    description: str
    color: str
    icon: str
    agents: tuple[str, ...]
    compositions: dict[str, tuple[StepSpec, ...]]
    workflows: tuple[Workflow, ...]
    source: str
    datasets: tuple[dict[str, Any], ...] = ()  # created at activation
    defaults: dict[str, dict[str, Any]] = field(default_factory=dict)  # agent settings at activation ("@slug" = dataset id)
    # The room's few plain settings: {key, label, help?, targets: ["agent.setting", ...]} (one value, many agents)
    quick_settings: tuple[dict[str, Any], ...] = ()

    def out(self) -> dict[str, Any]:
        return {"key": self.key, "name": self.name, "order": self.order, "tagline": self.tagline, "description": self.description,
                "color": self.color, "icon": self.icon, "agents": list(self.agents),
                "compositions": {k: [s.out() for s in v] for k, v in self.compositions.items()},
                "workflows": [w.out() for w in self.workflows],
                "datasets": [{"slug": d.get("slug"), "name": d.get("name"), "description": d.get("description", "")} for d in self.datasets],
                "quick_settings": [dict(q) for q in self.quick_settings]}


def _step(spec: Any, where: str, problems: list[str]) -> StepSpec | None:
    if isinstance(spec, str):
        return StepSpec(use=spec)
    if not isinstance(spec, dict) or not isinstance(spec.get("use"), str):
        problems.append(f"{where}: a step is a sub-agent key or {{use: key, ...}}")
        return None
    on_error = spec.get("on_error")
    if on_error is not None and on_error not in ON_ERROR:
        problems.append(f"{where}.{spec['use']}: on_error must be one of {', '.join(ON_ERROR)}")
        on_error = None
    cfg = spec.get("config") or {}
    if not isinstance(cfg, dict):
        problems.append(f"{where}.{spec['use']}: config must be a mapping")
        cfg = {}
    return StepSpec(use=spec["use"], enabled=bool(spec.get("enabled", True)), on_error=on_error, label=spec.get("label"), config=cfg,
                    locked=bool(spec.get("locked", False)))


def expand_from_agents(w: dict[str, Any], agents: list[str]) -> list[dict[str, Any]]:
    """`steps: from_agents`: the workflow runs EVERY agent of the room, so a newly added agent joins the autopilot
    without anyone editing the workflow. Order: `order` (explicit sequence) first, then the other agents in the order
    of the room's `agents:` list, then `finish` (e.g. the report). `step_options` gives per-agent {label, overrides,
    on_error, side_step, condition}; an agent without options is an additive extra: a side step that never stops the run."""
    order = [str(a) for a in w.get("order") or []]
    finish = [str(a) for a in w.get("finish") or []]
    opts = w.get("step_options") or {}
    seq = [a for a in order if a not in finish]  # `order` may also name an agent of another room (e.g. quality_fact_gate)
    seq += [a for a in agents if a not in seq and a not in finish]
    seq += [a for a in finish if a in agents]
    out = []
    for a in seq:
        o = dict(opts[a]) if a in opts and opts[a] else {"side_step": True, "on_error": "continue"}
        out.append({"agent": a, **o})
    return out


def parse_team(data: Any, source: str) -> tuple[Team | None, list[str]]:
    problems: list[str] = []
    if not isinstance(data, dict) or not isinstance(data.get("key"), str):
        return None, [f"{source}: a team file needs a key"]
    comps: dict[str, tuple[StepSpec, ...]] = {}
    for agent_key, steps in (data.get("compositions") or {}).items():
        if not isinstance(steps, list) or not steps:
            problems.append(f"{source}: compositions.{agent_key} must be a non-empty list")
            continue
        parsed = [_step(s, f"{source}: compositions.{agent_key}", problems) for s in steps]
        comps[str(agent_key)] = tuple(s for s in parsed if s is not None)
    workflows = []
    for w in data.get("workflows") or []:
        if isinstance(w, dict) and w.get("steps") == "from_agents":
            w = {**w, "steps": expand_from_agents(w, [str(x) for x in data.get("agents") or []])}
        if not isinstance(w, dict) or not w.get("key") or not w.get("name") or not isinstance(w.get("steps"), list):
            problems.append(f"{source}: each workflow needs key, name and steps")
            continue
        trigger = w.get("trigger", "manual")
        if trigger not in ("manual", "schedule", "webhook"):
            problems.append(f"{source}: workflow {w['key']}: trigger must be manual, schedule or webhook")
        steps = tuple({"agent": s} if isinstance(s, str) else dict(s) for s in w["steps"])
        workflows.append(Workflow(key=str(w["key"]), name=str(w["name"]), description=str(w.get("description") or ""), trigger=trigger,
                                  every_minutes=int(w["every_minutes"]) if w.get("every_minutes") else None,
                                  require_approval=bool(w.get("require_approval", True)), steps=steps, autopilot=bool(w.get("autopilot", False)),
                                  replaces=tuple(str(x) for x in w.get("replaces") or [])))
    datasets = []
    for d in data.get("datasets") or []:
        if not isinstance(d, dict) or not d.get("slug") or not d.get("key_field") or not isinstance(d.get("fields"), list):
            problems.append(f"{source}: each dataset needs slug, key_field and fields")
            continue
        if d["key_field"] not in {f.get("key") for f in d["fields"] if isinstance(f, dict)}:
            problems.append(f"{source}: dataset {d['slug']}: key_field '{d['key_field']}' is not one of its fields")
        datasets.append(dict(d))
    defaults = {str(k): dict(v) for k, v in (data.get("defaults") or {}).items() if isinstance(v, dict)}
    quick = []
    for q in data.get("quick_settings") or []:
        targets = q.get("targets") if isinstance(q, dict) else None
        if not isinstance(q, dict) or not q.get("key") or not q.get("label") or not isinstance(targets, list) or not targets \
                or not all(isinstance(t, str) and t.count(".") == 1 for t in targets):
            problems.append(f"{source}: each quick setting needs key, label and targets ['agent.setting', ...]")
            continue
        quick.append({"key": str(q["key"]), "label": str(q["label"]), "help": str(q.get("help") or ""), "targets": [str(t) for t in targets]})
    team = Team(
        key=data["key"], name=str(data.get("name") or data["key"]), order=int(data.get("order", 100)),
        tagline=str(data.get("tagline") or ""), description=str(data.get("description") or ""), color=str(data.get("color") or "#0f766e"),
        icon=str(data.get("icon") or "Users"), agents=tuple(str(a) for a in data.get("agents") or []), compositions=comps,
        workflows=tuple(workflows), source=source, datasets=tuple(datasets), defaults=defaults, quick_settings=tuple(quick),
    )
    return team, problems


class Registry:
    """Everything discovered under one config root. Invalid manifests are reported in `problems` and left out."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.agents: dict[str, Manifest] = {}
        self.teams: dict[str, Team] = {}
        self.problems: list[str] = []

    # ---------------------------------------------------------------- loading
    def load(self) -> Registry:
        from aentazo.harness import tools as _tools  # noqa: F401  (registers the harness tools before validation)
        from aentazo.platform.tools import TOOLS

        known = set(TOOLS)
        for folder, kind in (("agents", "primary"), ("subagents", "subagent")):
            d = self.root / folder
            if not d.is_dir():
                continue
            for path in sorted(d.glob("*.yaml")):
                try:
                    m = load_manifest(path, known_tools=known)
                except ManifestError as exc:
                    self.problems += [f"{exc.source}: {p}" for p in exc.problems]
                    continue
                if m.kind != kind:
                    self.problems.append(f"{path.as_posix()}: kind '{m.kind}' does not belong in config/{folder}")
                    continue
                if m.key in self.agents:
                    self.problems.append(f"{path.as_posix()}: duplicate key '{m.key}'")
                    continue
                self.agents[m.key] = m
        tdir = self.root / "teams"
        if tdir.is_dir():
            for path in sorted(tdir.glob("*.yaml")):
                try:
                    data = yaml.safe_load(path.read_text(encoding="utf-8"))
                except yaml.YAMLError as exc:
                    self.problems.append(f"{path.as_posix()}: invalid YAML: {exc}")
                    continue
                team, problems = parse_team(data, path.as_posix())
                self.problems += problems
                if team is not None:
                    if team.key in self.teams:
                        self.problems.append(f"{path.as_posix()}: duplicate team '{team.key}'")
                    else:
                        self.teams[team.key] = team
        self._cross_check()
        return self

    def _cross_check(self) -> None:
        for team in self.teams.values():
            for key in team.agents:
                m = self.agents.get(key)
                if m is None or not m.is_primary:
                    self.problems.append(f"team {team.key}: '{key}' is not a primary agent manifest")
                elif m.team != team.key:
                    self.problems.append(f"team {team.key}: agent '{key}' declares team '{m.team}'")
            for agent_key, steps in team.compositions.items():
                m = self.agents.get(agent_key)
                if m is None or not m.is_primary:
                    self.problems.append(f"team {team.key}: composition for unknown primary agent '{agent_key}'")
                    continue
                if m.team != team.key:
                    self.problems.append(f"team {team.key}: composition of '{agent_key}' belongs in team '{m.team}'")
                for s in steps:
                    if s.use == SELF:
                        if not m.runner:
                            self.problems.append(f"team {team.key}: {agent_key} uses @self but has no runner")
                    elif s.use not in self.agents or self.agents[s.use].is_primary:
                        self.problems.append(f"team {team.key}: {agent_key} step '{s.use}' is not a sub-agent")
                uses = [s.use for s in steps]
                if len(set(uses)) != len(uses):
                    self.problems.append(f"team {team.key}: {agent_key} lists a step twice")
            if team.workflows:
                if len(team.workflows) > 2:
                    self.problems.append(f"team {team.key}: at most 2 workflows per room (one Autopilot + at most one other)")
                if sum(1 for w in team.workflows if w.autopilot) != 1:
                    self.problems.append(f"team {team.key}: exactly one workflow must be the room's Autopilot (autopilot: true)")
            for w in team.workflows:
                for s in w.steps:
                    if s.get("type") == APPROVAL or s.get("agent") == APPROVAL:
                        continue
                    if s.get("agent") not in self.agents or not self.agents[s["agent"]].is_primary:
                        self.problems.append(f"team {team.key}: workflow {w.key} step '{s.get('agent')}' is not a primary agent")
                    elif s.get("overrides"):
                        from aentazo.harness.bridge import config_schema as _schema

                        known = {f["key"] for f in _schema(self.agents[s["agent"]], self)}
                        for k in s["overrides"]:
                            if k not in known:
                                self.problems.append(f"team {team.key}: workflow {w.key} step '{s['agent']}' overrides unknown setting '{k}'")
        from aentazo.harness.bridge import config_schema

        for team in self.teams.values():
            for q in team.quick_settings:
                types = set()
                for t in q["targets"]:
                    agent_key, setting = t.split(".")
                    m = self.agents.get(agent_key)
                    field_ = next((f for f in config_schema(m, self) if f["key"] == setting), None) if m and m.is_primary else None
                    if field_ is None:
                        self.problems.append(f"team {team.key}: quick setting {q['key']}: '{t}' is not a setting of a primary agent")
                    else:
                        types.add(field_["type"])
                if len(types) > 1:
                    self.problems.append(f"team {team.key}: quick setting {q['key']}: its targets have different types {sorted(types)}")
        for m in self.agents.values():
            if m.is_primary and m.team not in self.teams:
                self.problems.append(f"{m.source}: team '{m.team}' has no config/teams/{m.team}.yaml")
            if m.is_primary and not m.runner and not self.composition_of(m.key):
                self.problems.append(f"{m.source}: a primary agent needs a runner or a composition")

    def check_runners(self) -> list[str]:
        """Import every runner (tests + startup). Kept out of load() so the registry can load during app imports."""
        problems = []
        for m in self.agents.values():
            if not m.runner:
                continue
            try:
                resolve_runner(m.runner)
            except Exception as exc:  # report every broken runner, not just the first
                problems.append(f"{m.key}: runner {m.runner} cannot be imported ({exc.__class__.__name__}: {exc})")
        return problems

    # ---------------------------------------------------------------- queries
    def get(self, key: str) -> Manifest | None:
        return self.agents.get(key)

    def primaries(self) -> list[Manifest]:
        return sorted((m for m in self.agents.values() if m.is_primary), key=lambda m: (self._team_order(m.team), m.order, m.key))

    def subagents(self) -> list[Manifest]:
        return sorted((m for m in self.agents.values() if not m.is_primary), key=lambda m: (m.group or "", m.order, m.key))

    def ordered_teams(self) -> list[Team]:
        return sorted(self.teams.values(), key=lambda t: (t.order, t.key))

    def _team_order(self, key: str) -> int:
        t = self.teams.get(key)
        return t.order if t else 999

    def composition_of(self, key: str) -> tuple[StepSpec, ...]:
        m = self.agents.get(key)
        team = self.teams.get(m.team) if m else None
        steps = team.compositions.get(key) if team else None
        if steps:
            return steps
        return (StepSpec(use=SELF),) if m is not None and m.runner else ()

    def tools_for(self, key: str) -> list[str]:
        """Every tool a primary agent's team may use (its own allowlist + each sub-agent's)."""
        m = self.agents.get(key)
        if m is None:
            return []
        keys = list(m.tools_allowlist)
        for s in self.composition_of(key):
            sub = self.agents.get(s.use)
            if sub is not None:
                keys += list(sub.tools_allowlist)
        return list(dict.fromkeys(keys))

    def effects_for(self, key: str) -> list[str]:
        out = []
        for s in self.composition_of(key):
            sub = self.agents.get(s.use)
            if sub is not None and sub.effect != "none":
                out.append(sub.effect)
        return list(dict.fromkeys(out))

    def out(self) -> dict[str, Any]:
        return {
            "teams": [t.out() for t in self.ordered_teams()],
            "primaries": [m.out() for m in self.primaries()],
            "subagents": [m.out() for m in self.subagents()],
            "problems": list(self.problems),
        }


def resolve_runner(path: str):
    module, _, attr = path.rpartition(".")
    fn = getattr(importlib.import_module(module), attr)
    if not callable(fn):
        raise TypeError(f"{path} is not callable")
    return fn


def config_root() -> Path:
    from aentazo.core.config import get_settings

    return get_settings().config_dir


@lru_cache(maxsize=4)
def _load(root: str) -> Registry:
    reg = Registry(Path(root)).load()
    for p in reg.problems:
        log.warning("agent registry: %s", p)
    return reg


def get_registry() -> Registry:
    return _load(str(config_root()))


def reload_registry() -> Registry:
    _load.cache_clear()
    return get_registry()
