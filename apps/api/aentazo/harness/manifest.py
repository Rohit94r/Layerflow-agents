"""Agent manifests: one YAML file per primary agent (config/agents/) or sub-agent (config/subagents/).

A manifest is the harness contract of an agent: what it is, which runner executes it, its typed I/O contract,
model profile, tool allowlist (deny by default), budgets, retry policy, approval policy, error policy, which
settings a client may override and its version. Secrets never belong here: they live in encrypted connections.

`parse_manifest()` validates everything it can without importing the runner (runners are imported lazily by the
team runner, and checked by `Registry.check_runners()` in tests and at API startup)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

KINDS = ("primary", "subagent")
MODEL_ROLES = ("fast", "writer", "embed", "vision", "none")
ON_ERROR = ("stop", "skip", "retry")
GROUPS = ("collect", "plan", "create", "optimise", "deliver")
# External effects a sub-agent may have. Every gated effect needs a human approval unless the client turns it off
# (code patches can never be applied without approval). `outreach` = anything sent to a lead or prospect (an email, an
# outreach campaign, a proposal): it is gated separately from team notifications and CRM pushes.
EFFECTS = ("none", "publish", "code_patch", "crm_push", "notify", "outreach")
GATED_EFFECTS = ("publish", "code_patch", "crm_push", "notify", "outreach")
ALWAYS_GATED = ("code_patch",)
RETRYABLE = ("network", "rate_limited", "timeout", "model_unavailable")
OVERRIDABLE = ("prompts", "tools_allowlist", "budgets", "approval", "rules", "model", "substeps", "schedule")
ACCESSORIES = ("none", "glasses", "headset", "cap", "bow", "antenna", "beanie", "visor")
FIELD_TYPES = ("text", "textarea", "number", "boolean", "select", "multiselect", "string_list", "connections", "dataset", "model")

KEY_RE = re.compile(r"^[a-z][a-z0-9_]{1,31}$")
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")
TOOL_RE = re.compile(r"^[a-z]+(\.[a-z_]+)+$")

BUDGET_KEYS = ("max_model_calls", "max_tokens", "max_tool_calls", "timeout_s", "max_items")
DEFAULT_BUDGETS: dict[str, int] = {"max_model_calls": 10, "max_tokens": 30000, "max_tool_calls": 60, "timeout_s": 900, "max_items": 50}
# Hard ceilings: a client override (or a bad manifest) can never exceed these.
BUDGET_CEILING: dict[str, int] = {"max_model_calls": 400, "max_tokens": 600_000, "max_tool_calls": 5000, "timeout_s": 7200, "max_items": 5000}


class ManifestError(ValueError):
    def __init__(self, source: str, problems: list[str]) -> None:
        super().__init__(f"{source}: " + "; ".join(problems))
        self.source = source
        self.problems = problems


@dataclass(frozen=True, eq=False)
class Budgets:
    max_model_calls: int
    max_tokens: int
    max_tool_calls: int
    timeout_s: int
    max_items: int

    def as_dict(self) -> dict[str, int]:
        return {k: int(getattr(self, k)) for k in BUDGET_KEYS}


@dataclass(frozen=True, eq=False)
class RetryPolicy:
    attempts: int = 1
    backoff_s: float = 2.0
    retryable: tuple[str, ...] = ("network", "rate_limited", "timeout")

    def as_dict(self) -> dict[str, Any]:
        return {"attempts": self.attempts, "backoff_s": self.backoff_s, "retryable": list(self.retryable)}


@dataclass(frozen=True, eq=False)
class Avatar:
    color: str = "#64748b"
    accessory: str = "none"

    def as_dict(self) -> dict[str, str]:
        return {"color": self.color, "accessory": self.accessory}


@dataclass(frozen=True, eq=False)
class Manifest:
    key: str
    name: str
    team: str
    kind: str
    description: str
    plain_language: str
    doing: str
    group: str | None
    base: str | None
    runner: str | None
    contract: str | None
    input_ref: str | None
    output_ref: str | None
    model: str
    system_prompt: str | None
    temperature: float
    max_tokens: int
    tools_allowlist: tuple[str, ...]
    budgets: Budgets
    retry: RetryPolicy
    approval: dict[str, bool]
    on_error: str
    requires_evidence: bool
    client_overridable: tuple[str, ...]
    config: tuple[dict[str, Any], ...]
    effect: str
    avatar: Avatar
    sample_input: dict[str, Any] | None
    version: str
    order: int
    source: str
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def is_primary(self) -> bool:
        return self.kind == "primary"

    @property
    def uses_model(self) -> bool:
        return self.model != "none"

    @property
    def prompt_key(self) -> str:
        """Key in the versioned prompt store (`prompts/agents/<key>.md`, workspace edits in prompt_versions)."""
        return f"agents/{self.key}"

    def needs_approval(self, effect: str, overrides: dict[str, Any] | None = None) -> bool:
        """Approval policy for one external effect: the manifest default, a client override (when the manifest
        allows `approval` overrides), and the hard rule that code patches are always approved by a human."""
        if effect not in GATED_EFFECTS:
            return False
        if effect in ALWAYS_GATED:
            return True
        default = bool(self.approval.get(effect, True))
        if overrides and "approval" in self.client_overridable:
            key = f"approve_{effect}"
            if isinstance(overrides.get(key), bool):
                return bool(overrides[key])
        return default

    def out(self) -> dict[str, Any]:
        return {
            "key": self.key, "name": self.name, "team": self.team, "kind": self.kind, "description": self.description,
            "plain_language": self.plain_language, "doing": self.doing, "group": self.group, "base": self.base,
            "runner": self.runner, "contract": self.contract, "inputs": self.input_ref, "outputs": self.output_ref,
            "model": self.model, "prompt_key": self.prompt_key if self.system_prompt else None, "temperature": self.temperature,
            "max_tokens": self.max_tokens, "tools_allowlist": list(self.tools_allowlist), "budgets": self.budgets.as_dict(),
            "retry": self.retry.as_dict(), "approval": dict(self.approval), "on_error": self.on_error,
            "requires_evidence": self.requires_evidence, "client_overridable": list(self.client_overridable),
            "config": [dict(f) for f in self.config], "effect": self.effect, "avatar": self.avatar.as_dict(),
            "sample_input": self.sample_input, "version": self.version, "order": self.order,
        }


def _int(value: Any, name: str, problems: list[str], *, lo: int = 0, hi: int | None = None) -> int:
    if isinstance(value, bool) or not isinstance(value, int | float):
        problems.append(f"{name} must be a number")
        return lo
    v = int(value)
    if v < lo or (hi is not None and v > hi):
        problems.append(f"{name} must be between {lo} and {hi if hi is not None else '∞'}")
        return max(lo, min(v, hi if hi is not None else v))
    return v


def _check_config_field(f: Any, i: int, problems: list[str]) -> dict[str, Any] | None:
    if not isinstance(f, dict):
        problems.append(f"config[{i}] must be a mapping")
        return None
    key, label, ftype = f.get("key"), f.get("label"), f.get("type")
    if not isinstance(key, str) or not KEY_RE.match(key):
        problems.append(f"config[{i}].key must be snake_case")
        return None
    if not isinstance(label, str) or not label:
        problems.append(f"config.{key}: label is required")
    if ftype not in FIELD_TYPES:
        problems.append(f"config.{key}: type must be one of {', '.join(FIELD_TYPES)}")
    if ftype in ("select", "multiselect") and not f.get("options"):
        problems.append(f"config.{key}: {ftype} needs options")
    out = dict(f)
    if ftype in ("select", "multiselect"):
        opts = []
        for o in f.get("options") or []:
            opts.append(o if isinstance(o, dict) else {"value": str(o), "label": str(o).replace("_", " ").capitalize()})
        out["options"] = opts
    return out


def parse_manifest(data: Any, source: str, *, known_tools: set[str] | None = None) -> Manifest:
    """Validate one manifest mapping. Raises ManifestError listing every problem at once."""
    problems: list[str] = []
    if not isinstance(data, dict):
        raise ManifestError(source, ["manifest must be a YAML mapping"])
    key = data.get("key")
    if not isinstance(key, str) or not KEY_RE.match(key):
        problems.append("key must be snake_case, 2–32 characters, starting with a letter")
        key = str(key or "invalid")
    kind = data.get("kind")
    if kind not in KINDS:
        problems.append(f"kind must be one of {', '.join(KINDS)}")
    for req in ("name", "team", "description"):
        if not isinstance(data.get(req), str) or not data.get(req, "").strip():
            problems.append(f"{req} is required")
    runner = data.get("runner")
    if runner is not None and (not isinstance(runner, str) or "." not in runner):
        problems.append("runner must be a dotted path like aentazo.agents.seo.keyword_locale.run")
    if kind == "subagent" and not runner:
        problems.append("a sub-agent needs a runner")
    group = data.get("group")
    if kind == "subagent" and group not in GROUPS:
        problems.append(f"group must be one of {', '.join(GROUPS)}")
    model = data.get("model", "none")
    if model not in MODEL_ROLES:
        problems.append(f"model must be one of {', '.join(MODEL_ROLES)}")
    effect = data.get("effect", "none")
    if effect not in EFFECTS:
        problems.append(f"effect must be one of {', '.join(EFFECTS)}")

    tools = data.get("tools_allowlist") or []
    if not isinstance(tools, list) or not all(isinstance(t, str) for t in tools):
        problems.append("tools_allowlist must be a list of tool keys")
        tools = []
    for t in tools:
        if not TOOL_RE.match(t):
            problems.append(f"tool '{t}' is not a valid tool key")
        elif known_tools is not None and t not in known_tools:
            problems.append(f"tool '{t}' is not registered in the tool registry")
    if len(set(tools)) != len(tools):
        problems.append("tools_allowlist has duplicates")

    raw_b = data.get("budgets") or {}
    if not isinstance(raw_b, dict):
        problems.append("budgets must be a mapping")
        raw_b = {}
    unknown_b = sorted(set(raw_b) - set(BUDGET_KEYS))
    if unknown_b:
        problems.append(f"unknown budget(s): {', '.join(unknown_b)}")
    b: dict[str, int] = {}
    for k in BUDGET_KEYS:
        # A sub-agent without a model gets no model budget; a primary's budget is shared by its whole team, whose
        # sub-agents may well call a model, so it keeps the default.
        no_model = k == "max_model_calls" and model == "none" and kind == "subagent"
        b[k] = _int(raw_b.get(k, 0 if no_model else DEFAULT_BUDGETS[k]), f"budgets.{k}", problems, lo=0 if no_model else 1,
                    hi=BUDGET_CEILING[k])

    raw_r = data.get("retry") or {}
    if not isinstance(raw_r, dict):
        problems.append("retry must be a mapping")
        raw_r = {}
    retryable = tuple(raw_r.get("retryable") or ("network", "rate_limited", "timeout"))
    bad_r = [r for r in retryable if r not in RETRYABLE]
    if bad_r:
        problems.append(f"retry.retryable: unknown error class(es) {', '.join(bad_r)}")
    backoff = raw_r.get("backoff_s", 2)
    if isinstance(backoff, bool) or not isinstance(backoff, int | float) or not 0 <= float(backoff) <= 60:
        problems.append("retry.backoff_s must be 0–60 seconds")
        backoff = 2
    retry = RetryPolicy(attempts=_int(raw_r.get("attempts", 1), "retry.attempts", problems, lo=1, hi=5), backoff_s=float(backoff),
                        retryable=retryable)

    raw_a = data.get("approval") or {}
    if not isinstance(raw_a, dict) or not all(isinstance(v, bool) for v in raw_a.values()):
        problems.append("approval must map effects to true/false")
        raw_a = {}
    unknown_a = sorted(set(raw_a) - {*GATED_EFFECTS, "audit_only"})
    if unknown_a:
        problems.append(f"approval: unknown effect(s) {', '.join(unknown_a)}")
    approval = {e: bool(raw_a.get(e, True)) for e in GATED_EFFECTS}
    approval["code_patch"] = True
    approval["audit_only"] = bool(raw_a.get("audit_only", False))

    on_error = data.get("on_error", "stop")
    if on_error not in ON_ERROR:
        problems.append(f"on_error must be one of {', '.join(ON_ERROR)}")
    overridable = data.get("client_overridable") or []
    bad_o = [o for o in overridable if o not in OVERRIDABLE] if isinstance(overridable, list) else ["(not a list)"]
    if bad_o:
        problems.append(f"client_overridable: unknown value(s) {', '.join(map(str, bad_o))}")
        overridable = [o for o in overridable if o in OVERRIDABLE] if isinstance(overridable, list) else []

    config = []
    raw_cfg = data.get("config") or []
    if not isinstance(raw_cfg, list):
        problems.append("config must be a list of fields")
        raw_cfg = []
    seen: set[str] = set()
    for i, f in enumerate(raw_cfg):
        checked = _check_config_field(f, i, problems)
        if checked is None:
            continue
        if checked["key"] in seen:
            problems.append(f"config.{checked['key']}: duplicate field")
        seen.add(checked["key"])
        config.append(checked)

    version = str(data.get("version", ""))
    if not SEMVER_RE.match(version):
        problems.append("version must be semver (e.g. 1.0.0)")
    temperature = data.get("temperature", 0.3)
    if isinstance(temperature, bool) or not isinstance(temperature, int | float) or not 0 <= float(temperature) <= 1.5:
        problems.append("temperature must be 0–1.5")
        temperature = 0.3

    prompts = data.get("prompts") or {}
    system_prompt = prompts.get("system") if isinstance(prompts, dict) else None
    if system_prompt is not None and (not isinstance(system_prompt, str) or not system_prompt.endswith(".md")):
        problems.append("prompts.system must be a .md path under prompts/")
    if model not in ("none", "embed") and not system_prompt:
        problems.append("an agent that uses a model needs prompts.system (client-overridable, versioned)")

    contract = data.get("contract")
    inputs = (data.get("inputs") or {}).get("schema") if isinstance(data.get("inputs"), dict) else None
    outputs = (data.get("outputs") or {}).get("schema") if isinstance(data.get("outputs"), dict) else None
    if not contract and not (inputs and outputs):
        problems.append("contract (or inputs.schema + outputs.schema) is required")

    raw_av = data.get("avatar") or {}
    accessory = raw_av.get("accessory", "none") if isinstance(raw_av, dict) else "none"
    if accessory not in ACCESSORIES:
        problems.append(f"avatar.accessory must be one of {', '.join(ACCESSORIES)}")
        accessory = "none"
    color = raw_av.get("color", "#64748b") if isinstance(raw_av, dict) else "#64748b"
    if not isinstance(color, str) or not re.match(r"^#[0-9a-fA-F]{6}$", color):
        problems.append("avatar.color must be a #rrggbb colour")
        color = "#64748b"

    sample = data.get("sample_input")
    if sample is not None and not isinstance(sample, dict):
        problems.append("sample_input must be a mapping like {text, url, items}")
        sample = None

    if problems:
        raise ManifestError(source, problems)
    return Manifest(
        key=key, name=data["name"].strip(), team=data["team"].strip(), kind=kind, description=data["description"].strip(),
        plain_language=str(data.get("plain_language") or data["description"]).strip(),
        doing=str(data.get("doing") or data["name"]).strip(), group=group, base=data.get("base"), runner=runner,
        contract=contract, input_ref=inputs or (f"{contract}#/input" if contract else None),
        output_ref=outputs or (f"{contract}#/output" if contract else None), model=model, system_prompt=system_prompt,
        temperature=float(temperature), max_tokens=_int(data.get("max_tokens", 800), "max_tokens", [], lo=16, hi=16000),
        tools_allowlist=tuple(tools), budgets=Budgets(**b), retry=retry, approval=approval, on_error=on_error,
        requires_evidence=bool(data.get("requires_evidence", False)), client_overridable=tuple(overridable), config=tuple(config),
        effect=effect, avatar=Avatar(color=color, accessory=accessory), sample_input=sample, version=version,
        order=int(data.get("order", 100)) if isinstance(data.get("order", 100), int) else 100, source=source,
        extra={k: v for k, v in data.items() if k in ("tags", "notes")},
    )


def load_manifest(path: Path, *, known_tools: set[str] | None = None) -> Manifest:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ManifestError(str(path), [f"invalid YAML: {exc}"]) from exc
    m = parse_manifest(data, path.as_posix(), known_tools=known_tools)
    if m.key != path.stem:
        raise ManifestError(path.as_posix(), [f"file name must match the key ('{m.key}.yaml')"])
    return m
