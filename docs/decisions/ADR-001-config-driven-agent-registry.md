# ADR-001: A config-driven agent registry with one harness for every agent

- **Status:** Accepted · **Date:** 2026-12-01

## Context

Providers need many agents (SEO, leads, quality, onboarding, …) and want to change their behaviour without a
developer. Agents hand-wired in code drift apart. Each one gets its own idea of retries, permissions and logging,
and the dashboard needs a code change for every new agent.

## Decision

- Every agent is a YAML manifest: `config/agents/` (client-visible primary agents) and `config/subagents/` (reusable
  steps). A manifest declares the runner, the typed contract, the model role, the versioned prompt, the tool
  allowlist (deny by default), budgets, retries, the approval policy, the error policy and what a client may override.
- Rooms (teams) are data: `config/teams/<team>.yaml` lists each primary agent's sub-agent steps, the datasets created
  on activation and the workflows.
- One harness runs everything (`aentazo/harness`): a primary agent executes as its sub-agent steps with a shared
  budget, nested run rows, checkpoints, approval gates and contract checks.
- A registered primary agent is also a platform agent kind, so validation, versioning, schedules, pipelines and the
  public run API need no per-agent code.

## Consequences

- Adding an agent means a manifest, a runner, a contract, a prompt and a test. `tests/harness/test_registry.py`
  enforces that all five exist.
- The registry is validated at startup and by `python -m aentazo.cli doctor`. An invalid manifest is left out and
  reported instead of breaking the API.
