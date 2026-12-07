# ADR-003: Human approval for every external effect

- **Status:** Accepted · **Date:** 2026-12-01

## Context

Agents can publish to a provider's website, push leads into a CRM, message their team and open code pull requests.
Each of these effects acts in the provider's name and may not be reversible.

## Decision

- A runner calls `call.gate(effect, …)` right before any external effect. If the workspace policy wants a human, the
  run pauses (`awaiting_approval`) at that exact sub-step with its items saved, and approval resumes it there.
- One approval releases one kind of effect: approving a CRM push does not also release a team notification.
- Every effect is gated by default. A workspace may switch off approval per effect in the agent's settings, except
  code patches, which always need a human and never touch dependencies, secrets, migrations or binaries.
- A rejection stops the run and records the reason, and the brain turns that reason into a lesson for the next run.

## Consequences

Runs can wait for hours, which is expected. The review queue (Review & Approval Assistant) and the room banners make
waiting work visible.
