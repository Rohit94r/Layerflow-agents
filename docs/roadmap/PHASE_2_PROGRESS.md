# Phase 2 implementation status

Updated 10 November 2026 against `BUILD.md` and the current repository.

Phase 2 is underway and its core local prototype is implemented. The Phase 2 release gate is **open**. Passing local tests does not establish production readiness, and documented capabilities below are marked by code evidence rather than the target plan.

## Capability matrix

| BUILD area | Status | Code evidence and limits |
|---|---|---|
| 2A Agent registry | Partial | `app/models/platform.py`, `app/agents/runtime.py`, `routers/workflows.py`; one JSON transform agent, tenant enable/disable and basic schemas exist. Registry lacks general model policy, eval metadata, cost/context budget enforcement and independent agent-run records. |
| 2B Tool registry | Partial | `app/tools/registry.py`; explicit schema-validated allowlist includes data selection/merge, college normalization and knowledge search. No browser, scraper, CRM, publishing or webhook tools; per-tool quotas and audit coverage are incomplete. |
| 2C Workflow engine | Partial | `app/services/workflows.py` and `routers/workflows.py`; versioned DAGs, schema validation, async runs, step logs, conditions, approvals, idempotency, version pinning, queue retries, deterministic non-retry for 4xx `ApiError`s, per-tool timeouts and queued/cooperative cancellation work. Cancellation is observed between steps; it cannot interrupt an in-flight provider call. Crash-safe external side-effect recovery remains missing. |
| 2D Automation | Partial | `Automation` model and dispatcher; interval, daily/weekly calendar schedules, polling, signed inbound webhook, record-change and workflow-completed triggers exist. Schedules use IANA timezones with DST gap handling, and all triggers share idempotency, run/concurrency caps and pause/resume. `failure_notify` sends a debounced operator alert through `services/alerts.py`. Event replay, weekday selection in the UI and delivery guarantees for alerts remain missing. |
| 2E Builder UI | Partial | `apps/web/components/workflow-builder.tsx` and `app/(app)/workflows/page.tsx` provide a visual linear step editor with tool/agent allowlists, condition branches, edge selectors, graph preview, server-side validation (`POST /workflows/validate`) and immutable version publishing. Drag-and-drop canvas layout and side-effect diff/preview remain missing. |
| 2F Workflow packs | Partial | `app/packs/catalog.py`; two installable workflows share one runtime. `evals/packs/*.json` adds code-backed acceptance fixtures checked by `tests/test_pack_evals.py`. Pack upgrade migrations, extension data schema, widgets and integrations remain missing. |
| 2G Tenant dashboard | Partial | Agent/workflow/run/automation/webhook/usage/onboarding pages and API-key settings exist. Navigation is not generated from installed packs/permissions; sources, audit and pack-specific pages are incomplete. |
| 2H Model gateway | Partial | Existing provider interface, circuit breaker and tenant task-model settings are reused. `services/model_policy.py` and `GET/PUT /settings/model-policy` let owners allow/deny models and providers, set a workspace default model and cap tokens per call; agent settings can narrow but not widen the policy. Provider credentials/configuration remain process-level; fallback routing, dollar cost accounting and concurrency slots are missing. |
| 2I Knowledge/RAG | Partial | `app/models/knowledge.py`, `services/knowledge.py`, `routers/knowledge.py`; tenant-scoped text/URL ingest, chunks, embeddings, lexical/vector search, versions, citations, delete/reindex and exact UTF-8 storage accounting. File upload/object storage and pgvector are absent; vectors are JSON in SQL and retrieval is bounded in-process. |
| 2J Browser/scraping pipeline | Missing as a generic capability | Existing TEN fetcher/research pipeline remains reusable, but no tenant source registry, domain policy, browser worker, normalized versioned entity pipeline or human conflict review is wired into Phase 2 workflows. |
| 2K APIs/SDK/webhooks/MCP | Partial | Scoped API keys, typed client methods, signed inbound triggers and signed outbound event delivery with durable retry/history exist. `routers/mcp.py` exposes MCP JSON-RPC 2.0 at `POST /api/v1/mcp` with workflow/run/pack tools guarded by API-key scopes. SDK registry release/build and external contract tests remain. |
| 2L Evaluation | Partial | Deterministic API, workflow, migration, queue, egress, isolation and pack-fixture tests exist. No grounding metrics, human feedback loop or latency/cost thresholds. |

## Verified local checks

- API test suite: **135 passed** (`apps/api/.venv/bin/python -m pytest -q` in `apps/api`, after the latest verified run).
- Web TypeScript check and production build: **passed** (`npm run typecheck`, `npm run build` in `apps/web`).
- Migration tests now compare tables, columns, indexes, unique constraints and foreign keys, and exercise each revision's upgrade/downgrade on SQLite. Docker/PostgreSQL staging, production backup restore, network firewall and deployment checks remain unverified because Docker/staging infrastructure is unavailable in this workspace.

## Release gate assessment

The local prototype demonstrates a tenant can install either of two packs, constrain model/provider policy, configure an agent, compose and validate a workflow graph in the visual builder, run versioned workflows asynchronously, inspect steps, use scoped API credentials or MCP from a client, pause for human approval, and trigger/receive signed webhooks. Interval, polling, calendar, record-change and workflow-completed triggers, retries/timeouts/cancellation, transactional usage reservations and operator-set limits are present. The gate remains open because durable continuation after worker loss and in-flight provider cancellation are unsolved; generic scraping, drag-and-drop/side-effect previews, pack upgrade/extension schema, pack quality metrics and external integration tests are incomplete; and PostgreSQL isolation/restore/load/security gates remain outstanding.

## Recommended completion order

1. Finish workflow execution safety: durable continuation after worker loss, cancellation of in-flight provider calls, event records and side-effect idempotency. Relevant: `apps/api/app/services/workflows.py`, `app/worker.py`, `app/models/platform.py`, `tests/test_workflows.py`.
2. Build the governed browser/data pipeline by extending the existing TEN fetcher/research modules, with source/domain policy, provenance, freshness, deduplication and review. Relevant: `app/services/fetcher.py`, `app/agents/`, new source models/routes/worker tasks.
3. Complete the visual builder with drag-and-drop layout and side-effect diff previews, and complete pack upgrades/extension data schemas, widgets and connector catalogue. Relevant: `apps/web/components/workflow-builder.tsx`, `app/packs/`, `app/tools/`.
4. Add pack quality metrics, SDK publication and external contract tests. Relevant: `evals/packs/`, `packages/typescript-sdk/`, OpenAPI.
5. Complete PostgreSQL staging, restore, load, egress and security exercises before treating the Phase 2 gate as closed.

Phase 1 release gates in `docs/roadmap/PHASE_1_REMAINING_WORK.md` remain independently open; Phase 2 implementation does not waive them.
