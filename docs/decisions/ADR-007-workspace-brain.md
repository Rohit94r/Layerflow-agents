# ADR-007: A workspace brain (memory, skills, chat agent, learning loop)

- **Status:** Accepted · **Date:** 2026-12-01

## Context

Agents that forget a reviewer's feedback repeat the same mistakes, and providers want to ask their agents questions
in plain language. Self-improving agents such as Nous Research's Hermes Agent show the pattern: bounded persistent
memory injected into prompts, reusable skills, and a learning loop after work is done.

## Decision

- **Memory:** small, bounded, workspace- and agent-scoped entries injected into every model step's system prompt.
  Agent-written entries can require approval, and entries that look like prompt injection or secret exfiltration are
  refused.
- **Skills:** versioned, reusable procedures that people or agents create and patch, and attach to agents.
- **Chat agent:** a tool-using agent per room or agent that runs inside the same harness: allowlisted tools, budgets,
  events, and approval gates on anything it starts.
- **Learning loop:** outcomes (finished, failed, rejected with a reason) become memory proposals for the agents
  involved.

## Consequences

The brain adds tables to the same Neon database and endpoints under `/api/v1`. It never bypasses the harness:
whatever it starts is a normal run with normal approvals. Details: [docs/platform/brain.md](../platform/brain.md).
