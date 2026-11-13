# Phase 3 implementation status

Updated 10 November 2026 against `BUILD.md`. Phase 3 work has started locally after implementing more of Phase 2. Neither the Phase 2 nor Phase 3 release gate is closed.

## Capability matrix

| BUILD area | Status | Evidence and limits |
|---|---|---|
| 3A Customer onboarding | Partial | `app/routers/tenancy.py` and `apps/web/app/(app)/onboarding/page.tsx` provide a guided checklist with database-derived and owner-overridable steps, progress, dismissal and audited activation. Workspace creation, invitations, roles, API-key management and acceptance exist. A single wizard that also captures branding, pack selection, integrations, model policy and approval policy is not complete; the checklist links out to those settings instead. |
| 3B Plans and metering | Partial | `app/routers/operations.py`, `app/services/metering.py`, `app/agents/runtime.py` and workflow/automation/knowledge routes expose database-backed usage and operator-configured limits for seats, workflow runs/concurrency, automation count, model tokens and knowledge bytes. Workflow-run admission writes an append-only `usage_ledger` row under a tenant row lock in the same transaction as the run. Provider dollar costs, browser/API volume, integration events and other storage are not fully metered. No billing or overage policy. |
| 3C Operator dashboard | Partial | `/platform/operations` is operator restricted and the Next.js console aggregates workspace status, usage and queue counts. Operators also get worker/model health, queue metrics, dead-letter inspection and retry, webhook delivery failures, audit search, per-tenant retention runs and reasoned read-only support-access tokens. Backup status and incident controls remain missing. |
| 3D Reliability/observability | Partial | Existing structured request logs, request IDs, worker heartbeat, queue retries, health routes and alerting are reused. The operator console exposes health, queue-age and ledger metrics plus dead-letter replay. Trace propagation across model/connectors, an external metrics backend, complete alert coverage, tested backup drills and incident procedures are absent. |
| 3E Scaling architecture | Partial | API/model/IO worker lanes are separate in the modular monolith. No representative mixed-tenant load test, independent browser workers, autoscaling, external queue, managed database or verified capacity target. |
| 3F Isolation tiers | Missing | No dedicated database/data boundary or dedicated deployment provisioning workflow. Shared logical tenancy must not be marketed as dedicated infrastructure. |
| 3G Data lifecycle | Partial | `GET /api/v1/settings/export` provides a tenant-scoped JSON export with password/session/encrypted-secret material omitted and a 50,000-row bound. Owners can suspend a workspace by requesting deletion; operators confirm the slug, purge tenant-owned rows, preserve users shared with other active tenants, and retry file cleanup through the retained deletion request. Tenant retention policy is stored via `GET/PUT /settings/retention` and applied by maintenance, including terminal webhook deliveries. Knowledge deletion removes versions/chunks. Backup recovery and compliance documentation remain absent. |
| 3H Workflow ecosystem | Partial | Two code-backed packs, versioned workflows and a small TypeScript SDK exist. Pack upgrade migrations, private catalogue, connector catalogue, certification and ecosystem analytics are absent. |

## Implemented in this pass

- Daily and weekly weekday automations use tenant local time and handle daylight-saving gaps; polling, record-change and workflow-completed triggers share the same idempotent dispatcher.
- Workflow tools have timeouts; queued runs can be cancelled, and running workflows observe cancellation between steps.
- Knowledge versions track exact UTF-8 storage bytes with migration backfill.
- Tenant usage and operator workspace/queue views are available. Operators can set limits; workflow runs/concurrency, enabled automations, invitation seats, JSON transform model tokens and knowledge bytes are checked.
- Workflow-run admission reserves usage in an append-only ledger under a tenant row lock, in the same transaction as the run.
- Owners can configure a workspace model policy (allowed/denied models, providers, default model, token ceiling) that agent routing cannot widen.
- Guided onboarding exposes derived and overridable setup steps with audited activation; API-key management is available in settings.
- MCP JSON-RPC is served at `POST /api/v1/mcp` with scoped workflow/run/pack tools.
- The operator console exposes health, metrics, dead-letter retry, delivery failures, audit search, retention runs and reasoned read-only support access.
- Tenant usage and operator dashboard pages are in the web app, with operator navigation gated by the platform role.
- Workspace JSON export, retention policy controls and owner-requested/operator-confirmed tenant purge, including configured site/artifact directory cleanup and a retained purge record.

## Verification and release gate

The latest complete local run reported **135 API tests passed**, the web TypeScript check and production build passed, and migration tests now assert index, unique and foreign-key parity plus per-revision upgrade/downgrade. Re-run after any later code edits before treating these counts as current.

Phase 3 is not complete. Some legacy agent/model paths are not included in the new quotas, model/provider dollar costs are not metered, and there is no complete self-service onboarding for every integration, dedicated isolation tier, production observability stack, backup drill or representative load benchmark. Export is synchronous and capped at 50,000 rows. Docker staging, backup/restore, HTTPS/firewall, monitoring, rollback and security review require external infrastructure and exercises.

## Next implementation order

1. Extend transactional metering coverage to every billable job, provider call and API path, then add an explicit overage/abuse policy. Relevant: `app/services/metering.py`, workflow/automation/knowledge routes, `app/agents/runtime.py`.
2. Complete the onboarding wizard so branding, pack selection, integrations, model policy and approval policy are configured in one audited flow. Relevant: `app/routers/tenancy.py`, `apps/web/app/(app)/onboarding/page.tsx`, settings components.
3. Provide a dedicated isolation tier or clearly document shared logical tenancy as the only supported tier. Relevant: migrations, provisioning, deployment configuration.
4. Add production observability and recovery evidence: external metrics/tracing, alert coverage, automated backup/restore drills and incident runbooks. Relevant: `app/routers/operations.py`, `app/worker.py`, `docs/operations/`.
5. Run PostgreSQL, restore, egress/network, load and security reviews before offering shared SaaS.
