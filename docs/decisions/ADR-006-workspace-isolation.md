# ADR-006: One install, many provider workspaces, strict isolation

- **Status:** Accepted · **Date:** 2026-12-01

## Context

One operator serves many providers (colleges, agencies, businesses) from one install. Each provider's data,
credentials, memory and history must never be visible to another.

## Decision

- Every row carries a workspace id: agents, runs, events, content, datasets, connections, API keys, memory, skills and
  chat sessions. Every query filters by the active workspace.
- Users get access through memberships (owner, admin, developer, operator, analyst, viewer). Platform admins without
  a membership get read-only support access, which is audited.
- Connection secrets are encrypted at rest (Fernet) and never returned by the API or written to events. Event data
  is redacted before it is stored.
- Plans enforce fair use at queue time: runs per day, concurrent runs, agents, records and API calls.

## Consequences

Adding a provider means adding a workspace row, never a deployment.
