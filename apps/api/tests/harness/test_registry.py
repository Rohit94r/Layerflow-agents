"""The registry is the source of truth: every manifest valid, every runner importable, every contract present, every
model-using agent has a prompt file, every team composition and workflow resolves. No hardcoded agent counts."""

from __future__ import annotations

import json

from aentazo.harness.contracts import repo_root
from aentazo.harness.registry import SELF, get_registry


def test_registry_loads_without_problems():
    reg = get_registry()
    assert reg.problems == [], "\n".join(reg.problems)
    assert reg.primaries() and reg.subagents() and reg.ordered_teams()
    assert reg.ordered_teams()[0].key == "seo", "the SEO room is listed first"


def test_every_runner_imports():
    reg = get_registry()
    assert reg.check_runners() == []


def test_every_definition_has_contract_prompt_and_test():
    reg = get_registry()
    root = repo_root()
    tests_dir = root / "apps" / "api" / "tests"
    test_sources = "\n".join(p.read_text(encoding="utf-8") for p in tests_dir.rglob("test_*.py"))
    for m in reg.agents.values():
        contract = root / (m.contract or "")
        assert contract.is_file(), f"{m.key}: missing contract {m.contract}"
        doc = json.loads(contract.read_text(encoding="utf-8"))
        assert isinstance(doc.get("input"), dict) and isinstance(doc.get("output"), dict), f"{m.key}: contract needs input + output"
        if m.uses_model and m.model != "embed":
            assert (root / "prompts" / "agents" / f"{m.key}.md").is_file(), f"{m.key}: missing prompts/agents/{m.key}.md"
        assert f'"{m.key}"' in test_sources, f"{m.key}: no test mentions this agent"


def test_compositions_reference_real_subagents_and_primaries_run_something():
    reg = get_registry()
    for p in reg.primaries():
        steps = reg.composition_of(p.key)
        assert steps, f"{p.key} has no steps"
        for s in steps:
            assert s.use == SELF or (reg.get(s.use) is not None and not reg.get(s.use).is_primary)
        # every tool a sub-step may use is part of the team's allowlist
        team_tools = set(reg.tools_for(p.key))
        for s in steps:
            sub = p if s.use == SELF else reg.get(s.use)
            assert set(sub.tools_allowlist) <= team_tools


def test_primary_agents_are_platform_kinds_but_not_engines():
    from aentazo.platform.catalog import AGENT_KINDS, validate_config

    reg = get_registry()
    for p in reg.primaries():
        info = AGENT_KINDS[p.key]
        assert info.harness is True
        cfg = validate_config(p.key, {}, require=False)
        assert isinstance(cfg, dict)
        if "substeps" in p.client_overridable and any(s.use != SELF and not s.locked for s in reg.composition_of(p.key)):
            assert "substeps_off" in cfg
