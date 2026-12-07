# ADR-005: Local models behind roles, not model names

- **Status:** Accepted · **Date:** 2026-12-01

## Context

Providers should not pay per token, and the hardware changes over time: a CPU VPS today, a GPU host or a hosted API
later.

## Decision

- Agents ask for a role (`fast`, `writer`, `embed`, `vision`), never a model name. The role maps to a model in the
  settings and can be overridden per workspace or per agent.
- Ollama is the default provider. An OpenAI-compatible endpoint is the alternative. Both sit behind one provider
  interface with a circuit breaker (3 failures → 60 s cool-down).
- The mock provider exists only for the offline test suite, and production refuses to start with it.

## Consequences

Moving to a GPU host or another provider is a configuration change (`OLLAMA_BASE_URL` / `MODEL_PROVIDER`), with no
agent changes.
