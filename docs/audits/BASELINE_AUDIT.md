# Phase 1 baseline and migration audit

**Date:** 10 November 2026  
**Baseline before Phase 1 edits:** 85 API tests passed in 5.02 seconds (`cd apps/api && python3 -m pytest`).  
**Verification after local Phase 1 edits:** 100 API tests passed in 6.15 seconds; `cd apps/web && npm run typecheck` passed.  
**Runtime limitation:** Docker is not installed in this environment. No production/staging database, VPS, backup target, or container runtime was accessed.

## Executive summary

The repository started as a single-workspace TEN editorial product with many tenant IDs already attached to data, but without multi-workspace identity, membership authorization, or worker ownership verification. Phase 1 adds a membership/session foundation, onboarding/invitations, tenant switching, platform operator routes, shared database-backed rate limits, tenant queue admission/fairness, outbound URL checks for WordPress and webhooks, and worker preflight validation. TEN remains the seeded legacy workspace and can retain its environment-based connector configuration during migration. New tenants do not inherit those TEN credentials.

The local code path and SQLite migrations are testable here. The Phase 1 release gate is **not fully proven**: there is no PostgreSQL staging deployment, full two-tenant coverage for every entity/cache/file/integration path, SSRF socket pinning, job cancellation/timeouts/usage metering, comprehensive composite tenant constraints/RLS, external backup restore, or repeatable deployment run. These are explicit release blockers; do not onboard a second production customer until they are closed.

## Verified baseline and current evidence

| Area | Evidence | Result / limit |
| --- | --- | --- |
| API regression baseline | `apps/api/tests/`; run before edits | 85 passed in 5.02s. |
| API tests after Phase 1 edits | `apps/api/tests/test_tenant_isolation.py`, `test_egress.py`, `test_queue_state.py`, `test_migrations.py` and existing suite | 94 passed in 5.67s at last full run. |
| Web static typing | `apps/web/package.json` `typecheck` script | `npm run typecheck` passed. No frontend browser test was run. |
| Existing TEN schema migration | `apps/api/alembic/versions/0001_initial_schema.py`, `0002_source_catalog_and_images.py`, new `0003_multitenant_foundation.py`; `tests/test_migrations.py` | Empty database schema matches model table/column sets; a seeded legacy TEN user/session upgrade verifies workspace, membership, active session and operator backfills. Index/FK/RLS assertions remain incomplete. |
| Test and staging infrastructure | `docker-compose.yml`, `scripts/backup.sh`, `scripts/restore_check.sh` | Docker unavailable; no live staging, image, backup, or restore drill performed. |
| Performance | `scripts/bench_model.py`, API test runtime | No reachable Ollama/container runtime or API load benchmark. Test wall time is not a production capacity benchmark. |

## Architecture and changed request flow

Browser calls same-origin `/api/v1` using `apps/web/lib/api.ts`; unsafe requests use the CSRF cookie/header. FastAPI routers use `current_principal()` in `apps/api/app/core/deps.py`. The session selects `active_tenant_id`; each request verifies an active `TenantMembership` and active tenant before resolving the principal. Roles come from the membership. `GET /auth/workspaces` lists memberships and `POST /auth/workspaces/switch` changes the server-side session after rechecking membership.

Setup creates an owner membership, an operator role and a singleton installation row. Invitation tokens are random, stored hashed, expire after seven days, and become unusable after acceptance. Login supports a tenant slug; when independently-created duplicate email/password identities are ambiguous, it returns a workspace choice. A shared database table stores rate limit windows across API processes.

Writes enqueue durable Postgres jobs in `apps/api/app/queue/jobs.py`. Claims prioritize tenants with fewer currently running jobs, then job priority and availability. Queue admission enforces the tenant `settings.limits.active_jobs` value (default 1,000). Before running a handler, `Worker._validate_job()` reloads the persisted job and checks the tenant and referenced article/publication/social post/source ownership. Invalid jobs fail before handler side effects. Model and IO lanes continue to be configured separately in `apps/api/app/worker.py`.

## Data model and tenant boundaries

Migration `0003_multitenant_foundation.py` adds tenant status, platform role, session active workspace, memberships, invitations, installation setup state, and shared rate-limit windows. Existing users are backfilled to one membership; existing sessions retain their user’s tenant. The first existing user receives operator role to preserve controlled platform administration.

`User.tenant_id` remains required and `(tenant_id,email)` remains unique for backward compatibility. A user accepted into another workspace can have memberships for both, but this identity representation is transitional: multiple duplicate user rows with one email are still possible and ambiguous duplicates require user selection. It is not a canonical global identity model.

Most existing API routes use `owned()` or tenant predicates. Added tests verify a second workspace’s article is hidden from list/search and returns 404 by ID. `ArticleVersion`, `ResearchPack`, and several event/metrics tables still rely on parent IDs instead of tenant-composite foreign keys. PostgreSQL RLS is not configured. This means API query discipline and worker checks remain security-critical. Expand tenant isolation coverage before production use.

## Security and operational findings

- New customer connector secrets use tenant-keyed encrypted records. Environment secrets/configuration are only consulted for the legacy `ten` slug to avoid cross-company fallback while preserving TEN migration compatibility. Move TEN values to tenant storage and remove legacy fallback before adding non-TEN environments that share the same process.
- WordPress and webhook destinations now reject non-public DNS/literal addresses and use HTTP clients that do not follow redirects. This is defense in depth, not full DNS-rebinding prevention: the validation lookup is not pinned to the later HTTP socket. A production egress firewall or pinned resolver/transport is still required. Scraper `Fetcher.check_url()` validates each redirect hop but also has a DNS-check/connect time-of-check race.
- `client_ip()` only honors forwarded IP chains when the direct peer falls within configured `TRUSTED_PROXY_CIDRS`. Configure the exact reverse-proxy ranges; leave empty when requests connect directly.
- Shared rate limiting is stored in the application database, avoiding a new Redis dependency. Old window rows are removed by worker housekeeping. At high request volume, measure Postgres write pressure before scaling API replicas.
- Queue fairness is best-effort by running-job count. It has no locked per-tenant concurrency slots, and concurrent claimers can exceed intended fairness. Queue caps and priorities are not a billing/usage meter.
- Integration secret key rotation/re-encryption, create/test/last-used metadata, per-connector action scopes, queue cancellation/timeouts, storage/page usage tracking, and centralized metrics are not implemented.
- `docker-compose.yml` uses `postgres:16-alpine`, `ollama/ollama:latest`, `caddy:2-alpine`, and app `:latest` tags. Production image pinning, API/worker pool sizing, external log/metrics collection, staging/prod separation and host firewall verification remain open.

## Migration, compatibility, backup and rollback plan

1. Take a verified off-host PostgreSQL backup and record the current Alembic revision before deploying migration 0003. Do not run this against production until a restore drill on a separate database passes.
2. Apply the additive migration with the API stopped or in maintenance mode. It backfills memberships/session workspace IDs and marks the earliest user as platform operator. The included SQLite fixture test preserves TEN user/session rows; it does not substitute for PostgreSQL staging.
3. Deploy API, worker and web code together. Keep existing TEN session cookies valid; `active_tenant_id` falls back to the user’s legacy tenant if null.
4. Validate TEN login, membership, discovery, review, publish dry-run, secrets, worker and health in staging. Create `SECOND_TEST_COMPANY`, invite an owner, and run the tenant-isolation acceptance suite.
5. Rollback code first only if the schema changes are backward-compatible. Migration 0003 has a downgrade for empty/staging rollback, but downgrading after memberships/invitations/workspace switches have been used discards those new relationships. Prefer forward repair or restore from the pre-upgrade backup; never downgrade production blindly.
6. `scripts/backup.sh` and `scripts/restore_check.sh` are existing mechanisms. They were not run here. Follow `docs/operations/BACKUP_RESTORE.md` and require a successful isolated restore before release.

## Deployment and capacity

Compose is a single-VPS baseline, not proof of production readiness. Keep Postgres/Ollama/internal worker ports private, terminate HTTPS at Caddy/reverse proxy, provide exact trusted proxy CIDRs, use SSH keys and host firewall rules, and store offsite backups. Set API SQLAlchemy pool sizes based on `replicas × (pool_size + max_overflow)` plus worker/maintenance connections; the current defaults are not validated against VPS DB limits. Capacity for five or six customer projects cannot be estimated from the repo alone: model choice, concurrency, scrape volume, article throughput, context size, VPS RAM/VRAM and DB pool must be benchmarked with representative workloads. `docs/operations/DEPLOYMENT.md` lists the required staging measurements.

## Phase 1 completion status

Second-pass release-gate review found and fixed an authorization wiring bug in `apps/api/app/routers/tenancy.py`: platform routes had passed the `require_platform_operator` dependency factory itself rather than the returned dependency, so the operator authorization was not being invoked. The routes now call `require_platform_operator()`, and the tenant test suite proves a non-operator is denied.

Local implementation and regression verification are complete for the work evidenced above. **The Phase 1 release gate remains open** until all the uncovered items listed here are addressed and staging restore/deploy tests pass. This is intentionally not labeled production-ready or safe for general customer onboarding.
