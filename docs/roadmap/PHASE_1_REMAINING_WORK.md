# Phase 1 release gate and next five tasks

Local Phase 1 foundation work is implemented and testable, but the release gate in `BUILD.md` is not closed. These are the next five development tasks in dependency order.

## Current status snapshot (10 November 2026)

- **Task 1 — partial.** `tests/test_migrations.py` now asserts tables, columns, indexes, unique constraints and foreign keys, and exercises each revision's upgrade/downgrade on SQLite. PostgreSQL catalog-level assertions, RLS evaluation and a production-shaped TEN snapshot rehearsal remain unverified.
- **Task 2 — partial.** `services/egress.py` validates outbound schemes, credentials and DNS answers, and webhook/WordPress clients keep redirects disabled. Integration secrets are tenant-scoped; the legacy environment fallback is restricted to the `ten` slug. Network-level egress enforcement, key IDs/rotation/re-encryption and connector last-used metadata remain open.
- **Task 3 — partial.** `tests/test_tenant_isolation.py` covers cross-tenant article list/read/search, malformed article/publish/distribute/social/discover jobs, invitation replay, duplicate-email login ambiguity, workspace switching and suspension. File/cache isolation, the remaining tenant-owned routes and PostgreSQL execution remain open.
- **Task 4 — partial.** Workflow-run admission now reserves usage in the append-only `usage_ledger` under a tenant row lock, and automations enforce run/concurrency caps. Strict per-tenant IO/model/integration lane slots, fetch/queue-duration accounting, measured default quotas and a representative benchmark remain open.
- **Task 5 — open.** Docker staging, pinned images, HTTPS/firewall, off-host backup, restore drills, central logging/metrics and production sizing require external infrastructure and have not been exercised in this workspace.

## 1. Complete database tenant integrity and migration proof

**Dependencies:** existing migration `0003_multitenant_foundation.py`; representative TEN staging backup.  
**Files:** `apps/api/app/models/`, `apps/api/alembic/versions/`, `apps/api/tests/test_migrations.py`, `docs/operations/BACKUP_RESTORE.md`.  
**Work:** audit every foreign key/unique constraint and add tenant-consistent composite constraints where appropriate; evaluate PostgreSQL RLS and connection tenant context; test indexes/FKs/uniqueness/policies; run upgrade from a production-shaped TEN snapshot and documented rollback/forward-repair.  
**Acceptance:** Postgres migration tests assert catalog-level constraints and no orphan/mismatched parent rows; TEN data counts/checksums match before/after; restore succeeds in isolated staging; downgrade/recovery behavior is documented and rehearsed.

## 2. Close outbound SSRF and secret lifecycle gaps

**Dependencies:** task 1’s staging setup; approved egress proxy/firewall design.  
**Files:** `apps/api/app/services/egress.py`, `services/fetcher.py`, `services/integrations.py`, `adapters/`, `core/security.py`, `routers/settings.py`, deployment network config.  
**Work:** pin DNS resolution to the actual connection or route traffic through an egress proxy; test redirects and rebinding; enforce network egress deny rules; migrate TEN env connector values into tenant encrypted records; remove TEN-only environment fallback; add secret key IDs/rotation/re-encryption and connector last-used/test/revoke metadata.  
**Acceptance:** automated tests and a staging network test show public request succeeds while loopback, RFC1918, link-local/metadata, reserved IPs, mixed DNS answers, rebinding and redirect-to-private are blocked before credentials/body are sent; no customer tenant can read or use another tenant’s secret; key rotation preserves decryptability and restore.

## 3. Expand end-to-end tenant isolation coverage

**Dependencies:** task 1 schema rules; task 2 connector/egress behavior.  
**Files:** `apps/api/tests/test_tenant_isolation.py`, API routers/services, worker, file/cache/export paths.  
**Work:** create a reusable TEN/SECOND_TEST_COMPANY fixture and cross-tenant read/mutate/search/export/settings/audit/job/event/secret/publication/social/file/cache cases. Add malformed job cases for article, publication, social post, source, persisted job, and connector, asserting no mutation or external adapter call. Include user invitation, duplicate email, tenant switching/removal/suspension and invitation expiration/replay.  
**Acceptance:** every tenant-owned route and side-effect path has a positive tenant A case plus negative tenant B case; tests assert no external call, no file/cache leak, and no database mutation on mismatch; suite passes against SQLite and PostgreSQL.

## 4. Finish tenant capacity accounting and queue controls

**Dependencies:** task 3 verifies persisted tenant ownership; representative workload benchmark.  
**Files:** `apps/api/app/queue/jobs.py`, `app/worker.py`, `app/models/ops.py`, usage endpoints/dashboard and tests.  
**Work:** add strict per-tenant lane slots, cancellation and execution timeouts; record queue wait/run duration, pages, model tokens/time and storage; expose per-tenant usage; set measured default quotas and alert thresholds.  
**Acceptance:** stress test shows one tenant cannot starve or exceed configured concurrency for IO/model/integration lanes; cancellation stops before side effects or marks idempotent state safely; usage totals reconcile against test jobs/model runs/fetched pages.

## 5. Establish production-like release operations

**Dependencies:** tasks 1–4; secured staging host.  
**Files:** `docker-compose.yml`, `Dockerfile*`, `scripts/backup.sh`, `scripts/restore_check.sh`, `docs/operations/`, monitoring/log configuration.  
**Work:** pin reviewed image digests; size pool/worker concurrency from measured hardware; configure HTTPS/firewall/SSH, trusted proxy CIDRs, off-host backup, logs/metrics/alerts and separate staging/prod secrets; execute staged deployment, restore, rollback and incident exercises.  
**Acceptance:** repeatable staging deploy from a clean checkout; Postgres/Ollama/admin ports are unreachable externally; restore meets recorded RTO/RPO; dashboards/alerts show queue age, failures, model health, DB pool and disk; release operator completes TEN and SECOND_TEST_COMPANY gates.

## Unverified / not included in local completion

No Docker-based staging, live PostgreSQL migration, backup/restore, HTTPS/firewall, image pinning, central logging, infrastructure-level egress test or production sizing was possible here. Current isolation tests cover article read/list/search and one malformed article job; they are not full isolation proof. Application-side outbound DNS checks do not prevent rebinding. Composite tenant FKs/RLS, strict concurrency slots, job cancellation/timeouts and usage metering remain incomplete. Do not onboard a production second tenant until tasks 1–5 and the `BUILD.md` release gate pass.
