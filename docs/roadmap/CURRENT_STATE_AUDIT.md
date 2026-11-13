# LayerFlow — Current State Audit

**Audit date:** 10 November 2026  
**Scope:** existing repository implementation, schema, tests, configuration, and deployment files, compared with the product direction in [`multipleproduct.md`](../../multipleproduct.md).  
**Audit mode:** inspection only. No application code, configuration, dependencies, database, or deployment was changed. This report is the only requested artifact.

> The request named `MULTI_PRODUCT.md`; that exact path does not exist in the repository. The matching brief is `multipleproduct.md` (lowercase, no underscore), and that file was read in full.

## Executive summary

LayerFlow is a substantially implemented **single-tenant editorial/content operations application** for TEN. It has a Next.js dashboard, FastAPI API, PostgreSQL/SQLite ORM schema and Alembic migrations, cookie-session authentication, role checks, a PostgreSQL table-backed queue, deterministic article state transitions, discovery and research agents, an Ollama/OpenAI-compatible provider interface, SEO checks, review gates, idempotent publishing adapters, and Docker Compose deployment. This is verified in code and in a broad API/unit test suite; see the feature matrix and evidence below.

The code is **not yet a multi-company SaaS platform**. Most business tables and API list/detail routes are tenant-scoped, but a user belongs to exactly one tenant, login selects a user by email globally, there is no tenant membership/switching/onboarding or pack selection, and the UI hard-codes the editorial navigation. More importantly, the tenant boundary is not enforced in the database with row-level security or composite tenant foreign keys, and several worker paths load related entities by ID without asserting that their tenant matches the job. Those paths rely on IDs being created correctly and must be hardened before shared hosting of customer data.

The existing architecture can support **a small, controlled second tenant after isolation/auth work**, because `tenant_id` is already a first-class field across many tables, tenant settings are JSON-configurable, prompts can be versioned per tenant, and queue jobs carry a tenant ID. It cannot yet support multiple independent customer products as described in the brief: workflows, schemas, agent availability, destinations, model provider, and UI are still global or editorial-shaped. A college catalog requires a new evidence-backed domain model and workflow pack, not just a new prompt or company name.

The most urgent risks before onboarding a second company are:

1. **Tenant identity and authorization gaps:** single-tenant user association, global email lookup, no membership model, no database tenant RLS, and worker-side parent/job ownership checks are incomplete.
2. **Shared global integration credentials:** `get_secret` falls back to environment credentials for WordPress, webhook, and LinkedIn client secret; every tenant without an override can inherit the same deployment secret.
3. **Network boundary risks:** fetcher validates DNS results and then lets HTTPX resolve/connect separately, leaving a DNS-rebinding window; proxy-derived client IP is trusted from `X-Forwarded-For` in rate limiting; tenant-configured outbound connector URLs need explicit policy.
4. **Shared queue capacity:** model and IO lanes are separate, but all tenants share priority-ordered queues and one global model provider. There is no tenant quota, fair scheduling, queue isolation, or usage accounting.
5. **Deployment limits:** current Compose memory caps and single worker are a single-instance baseline; the app database pool may open up to 20 connections per API process, and Ollama uses an unpinned `latest` image.

**Recommendation:** retain and extend the current API, schema, queue, deterministic orchestration, fetcher, model interface, SEO rules, adapter contracts, prompt store, and dashboard components. Do not rewrite the TEN engine. First prove isolation with a second seeded tenant in tests, then implement tenant membership/context, secure integration scoping, and queue ownership/fairness; only then build one narrow second workflow pack, such as the college catalog pilot.

## Implemented / partially implemented / missing matrix

“Implemented” below means code exists in the repository. It does not imply a production SLA or feature completeness. Documentation by itself is not treated as implementation evidence.

| Capability | Status | Code evidence and limits |
| --- | --- | --- |
| TEN editorial dashboard and workflow | **Implemented** | Next.js routes exist for Dashboard, News, Studio, Review, SEO, Calendar, Social, Settings in `apps/web/app/(app)/` and the full article API pipeline exists in `apps/api/app/routers/articles.py`, `feed.py`, `seo.py`, and `publications.py`. End-to-end test exercises discovery through approval and publish in `apps/api/tests/test_api.py`. |
| Tenant-scoped primary records | **Partially implemented** | `Tenant`, `User`, `Source`, `FeedItem`, `Topic`, `Article`, `Job`, `Publication`, `SocialPost`, `SitePage`, secrets, prompt versions, and state have tenant identifiers or tenant parents. Typical list and detail routes filter/check tenant. There is no user-to-many-tenant membership model, no RLS, and no composite tenant FK enforcement. See tenancy assessment. |
| Tenant-specific config/brand/prompts | **Partially implemented** | `Tenant.settings` stores JSON; `tenant_settings.py` merges defaults; `PromptVersion` is tenant-scoped; prompt retrieval uses `tenant_id`. But baseline prompts/config/templates are repository files, prompt composition uses fixed `persona/ten`, and several settings have TEN/global fallbacks. No configurable workflow packs. |
| Tenant onboarding/workspace switching | **Missing** | `User.tenant_id` is a single FK, `/auth/setup` creates the first owner for `TENANT_DEFAULT`, login searches by email globally, and UI shows the user’s one tenant name with no selector. No invite, membership, tenant create/switch, plan, billing, suspend, or customer deletion endpoints found. |
| Tenant roles and authorization | **Partially implemented** | `owner`, `editor`, `reviewer` roles and `require()` are enforced by API dependencies. There are no platform/operator role or tenant membership checks because a principal contains exactly one tenant. Roles are coarse (publish permission includes reviewer). |
| PostgreSQL schema and migrations | **Implemented** for current app; **partially implemented** for SaaS integrity | SQLAlchemy models and two Alembic migrations exist; tests run migrations and compare table/column names. Some child records inherit tenant only through parent and several job/audit/eval IDs are not foreign keys. Migration test does not compare indexes, uniqueness, or FK definitions. |
| Durable job queue/retries | **Implemented** for one shared deployment | `jobs.py` implements dedupe, `FOR UPDATE SKIP LOCKED`, attempts, backoff, visibility timeout and terminal failures. Tests cover claim, retry and stale recovery. Claim ordering is global by priority/time, without tenant fairness/limits; multiple tenant job ownership checks need tightening. |
| Deterministic editorial orchestration | **Implemented** | `orchestrator.py` routes research→write→edit→SEO→QA with revision policy and transition audit. `state.py` contains legal state transitions. It is fixed to the editorial stages and article state model, not a generic workflow-definition runtime. |
| Reusable workflow packs / customer-specific agents | **Missing** | Worker dispatch is a hard-coded `if` chain of known job types (`worker.py::_handle`); queues have a fixed job-type set; playbooks/categories are editorial. No pack registry, workflow schema, tenant enablement, per-workflow UI or versioned customer data schemas. |
| Local model hosting | **Implemented** as an option | Compose includes Ollama in `local-model` profile, provider supports generation, JSON schema request format, embeddings, model health. Default model names and `MODEL_CONCURRENCY=1` are config. No GPU-specific deployment or benchmark-derived throughput guarantee. |
| Multiple model providers | **Partially implemented** | Provider interface supports mock, Ollama and one OpenAI-compatible endpoint. Provider selection is process/global; tenant settings can choose model names/parameters but not an independently credentialed provider endpoint. |
| News discovery | **Implemented** for configured editorial sources | RSS/GDELT/EDGAR/etc parsers, source catalog, scoring, dedupe and discovery are implemented in services and agents, with fixtures/tests. Coverage depends on configured sources; no universal web discovery guarantee. |
| Public web fetching and extraction | **Partially implemented** | `Fetcher` has HTTP(S)-only, private-IP checks, redirect rechecks, byte/timeout limits, per-domain delay, robots check and cache; extraction uses Trafilatura/readability fallback and injection flags. It has no browser-rendering crawler, structured college extraction/reconciliation, source-rights registry, durable per-source policy/retention management, or DNS pinning. |
| SEO metadata and technical audits | **Partially implemented** | SEO agent validates title/meta/slug, generates structured metadata and internal-link inventory; site crawl/audit checks page metadata and schema. Search autosuggest is scraped/keyless and unstable. No Search Console integration, ranking telemetry, robust keyword volume data, or ranking guarantees. |
| Human review and approval gate | **Implemented** for article publishing | Article state model blocks scheduling pre-approval; API tests verify this. Workflow is article-centric; college data changes and customer-specific external writes lack generic approval stages. |
| Publishing adapters | **Partially implemented** | Export, TEN static/SFTP, WordPress, webhook, LinkedIn adapters exist; publishing uses review, idempotency keys and state checks. Credentials and some integration config have process-global environment fallbacks. Adapter URLs/policies and per-tenant isolation need strengthening. |
| API/webhook customer integration | **Partially implemented** | Internal REST API and outbound webhook adapter exist. No documented/versioned customer API contract, API keys/service accounts, inbound event authentication, delivery retries/signature policy coverage, or MCP server surfaced by code. |
| Usage metering/quotas/billing | **Missing** | Model runs record token counts/latency; queue stats exist. There is no per-tenant usage aggregation/quotas, billing, rate plan, fetch accounting, or admission control. |
| Audit/operations | **Partially implemented** | `AuditLog`, health endpoint, worker heartbeat, alerts, disk checks, job logs, retention helper and runbook exist. Process-level limiter and heartbeat/health are instance-oriented; no tenant incident/export/deletion controls or external metrics/tracing. |
| Docker deployment | **Implemented** for single VPS | Compose includes Caddy, Next web, API, worker, Postgres, optional Ollama, named volumes and health checks. It is a one API/one worker/one database stack; no staged multi-environment, managed DB, orchestration, autoscaling or per-tenant deployment management. |
| College directory/catalog workflow | **Missing** | No institution/program/campus/admissions models, source field provenance schema, change history/reconciliation, college workflow, or customer-facing data/API views. Existing `SitePage` is SEO page inventory, not a catalog record. |

## Existing architecture and request/job flows

### Request flow

1. Browser uses same-origin `/api/v1` through `apps/web/lib/api.ts`, sends the HTTP-only session cookie automatically and attaches the readable CSRF cookie as `X-CSRF-Token` on mutations.
2. FastAPI includes routers under `/api/v1` in `apps/api/app/main.py`.
3. `current_principal()` in `apps/api/app/core/deps.py` hashes the session cookie, loads its `User`, validates expiry and active status, checks CSRF on unsafe methods, applies an in-process rate limiter, then returns the tenant attached to that user.
4. Routers generally use `require(role)` for writes and `owned(db, model, id, tenant_id, ...)` or explicit `tenant_id` predicates for tenant-owned records.
5. Mutations write audit events and commit; article stage actions enqueue jobs rather than running model work in the request.

Evidence: `apps/api/app/core/deps.py:57-107`, `apps/api/app/routers/common.py:22-27`, `apps/api/app/routers/articles.py` and `feed.py`; browser client `apps/web/lib/api.ts:1-4,51-95`.

### Job flow

1. `enqueue()` validates a fixed job type and deduplicates active work by tenant/type/article or payload dedupe key (`apps/api/app/queue/jobs.py:57-99`).
2. `claim()` locks the top queued row with PostgreSQL `FOR UPDATE SKIP LOCKED`, then atomically marks it running (`jobs.py:102-133`).
3. Worker runs model jobs and IO jobs in separate asyncio lanes. Defaults are one model concurrency and two IO concurrency (`apps/api/app/worker.py:314-320`, config `apps/api/app/core/config.py:98-104`).
4. `Worker.process()` loads the tenant from `job.tenant_id` and builds `AgentContext`; the job handler dispatches through a fixed job-type `if` chain (`worker.py:37-92,107-120`).
5. Job heartbeat refreshes the visibility timestamp; exceptions retry with backoff, permanent errors fail, stale jobs requeue, and successful article stages route through the deterministic orchestrator (`worker.py:140-199,230-267`; queue `jobs.py:155-191`).
6. Worker housekeeping schedules publication, scans every tenant for discovery cadence, checks global model health, disk and retention (`worker.py:240-297`).

The model lane and IO lane prevent a long generation from blocking publish/fetch IO. They do not provide tenant fairness: `claim()` has no `tenant_id` ordering/quota, so a tenant with many high-priority jobs can consume shared slots. The queue claim index is `(status, available_at, priority)` and not tenant-partitioned (`apps/api/app/models/ops.py:13-24`).

### Content workflow

Current article path is fixed: discovery candidate → topic/article → research evidence pack → writing → deterministic/editor model pass → SEO → critic/QA → review → schedule → adapter publish → optional LinkedIn distribution. The state machine and queue route this flow. See `apps/api/app/agents/orchestrator.py:1-5,63-141`, `apps/api/app/agents/state.py:5-52`, worker job handlers and API test `apps/api/tests/test_api.py:132-169`.

## Database and tenant-isolation assessment

### What exists

- `tenants` has unique slug, name, domain, timezone and JSON settings (`apps/api/app/models/tenancy.py:13-23`).
- `users` has one required `tenant_id`, unique `(tenant_id,email)`, one role, active flag and password hash (`tenancy.py:25-40`).
- Tenant identifiers are present on primary content/discovery/operations entities: `Source`, `FeedItem`, `Topic`, `Article`, `Job`, `Publication`, `SocialPost`, `SitePage`, `IntegrationSecret`, `PromptVersion`, `KVState`, and audit/metrics rows. Many common keys are tenant-prefixed, including `(tenant_id, canonical_url)`, `(tenant_id,url)`, `(tenant_id,site,url)`.
- API ownership helper returns 404 if the loaded row’s `tenant_id` differs; list endpoints commonly include tenant filters. `Principal.tenant_id` comes from the authenticated user, not a request parameter.
- Secrets and prompt versions are tenant-scoped in their own tables. Prompt lookup explicitly filters tenant in `services/prompts.py:77-85`.

### Important gaps

1. **No multi-tenant identity model.** A user has a single `tenant_id`; there is no membership table or active tenant context. Login uses `lower(email)` across all users with `limit(1)` (`routers/auth.py:94-112`), although uniqueness is only per tenant. The user cannot select the intended workspace if the same email belongs to two companies.
2. **Bootstrap/setup is instance-first, not customer onboarding.** `/auth/setup` counts all users globally and creates the first owner in the configured/default tenant; it does not create customer tenants or invite users (`auth.py:47-91`).
3. **No RLS and no composite tenant foreign keys.** Application queries are the primary guard. For example, `Article.topic_id` references `topics.id` but does not enforce matching tenant (`models/content.py:30-53`); `FeedItem.source_id` similarly lacks a tenant-consistent composite FK (`models/discovery.py:35-50`). IDs alone can create cross-tenant relations if code paths are wrong.
4. **Tenantless child tables rely on parent joins.** `ArticleVersion`, `ResearchPack`, and `ReviewAction` have `article_id` but no own tenant column (models/content.py:56-92). This is reasonable if every access first verifies the parent, but increases the cost of auditing queries. Job events, model runs, audit logs and eval rows have `tenant_id` without tenant FK in `models/ops.py:47-60,110-173`.
5. **Worker queries trust IDs across tenancy.** `Worker.process()` builds context using job tenant, but several follow-on worker/agent handlers load `Article`, `Publication`, `SocialPost`, or `Tenant` by ID (`worker.py:148-183`; `agents/publisher.py` loads publication/article/tenant by primary key). Parent/job tenant equality is not consistently asserted. A malformed/stale/misassociated job can therefore operate on an entity under another tenant’s context or integration config.
6. **Cross-tenant uniqueness is mixed.** `Publication.idempotency_key` is globally unique (`models/ops.py:63-84`) while article slug has no tenant-scoped unique constraint (`models/content.py:30-51`). The idempotency key currently embeds tenant slug in `agents/publisher.py`, reducing collision likelihood, but the schema does not model uniqueness explicitly as tenant-scoped.
7. **Migration verification is shallow.** `apps/api/tests/test_migrations.py:16-31` compares tables and columns only; despite its docstring, it does not assert indexes, unique constraints, foreign keys, RLS, or tenant integrity.
8. **No tenant boundary regression suite.** Existing test fixtures create only the TEN tenant (`tests/conftest.py:176-188`); API tests cover roles and workflow but not same-email membership, cross-tenant object IDs, cross-tenant job/entity mismatch, file/cache isolation, or connector separation.

**Assessment:** multi-tenant records exist, but tenant isolation is application convention, not an end-to-end verified boundary. Suitable for TEN’s current single tenant. Not yet suitable to claim independent customer data isolation without the second-tenant test matrix and worker/API hardening.

## Authentication and security assessment

### Positive controls present

- Passwords use Argon2id; session cookies contain random tokens whose SHA-256 hashes are stored. Session cookie is HttpOnly and SameSite=Lax; CSRF uses a double-submit cookie/header (`apps/api/app/core/security.py:20-43`, `routers/auth.py:23-44`).
- Mutating authenticated requests check CSRF and role; login and setup have rate limits; setup closes once a user exists (`core/deps.py:86-105`, `routers/auth.py:57-66,94-110`).
- Production startup rejects a short/default APP_SECRET_KEY and rejects `DISABLE_AUTH=true` (`core/config.py:110-118`).
- Integration secrets are Fernet-encrypted at rest and API view reports configured flags rather than returning secret values (`services/integrations.py:35-67`, settings router).
- Fetcher limits URL scheme, private/reserved IP, redirect hops, response size and timeout; tested against private addresses and redirect (`services/fetcher.py:135-152,230-293`; `tests/test_fetch_feeds.py:20-60`).
- Article external publishing is behind approval and adapters; article content passes deterministic checks and is versioned.

### Critical issues and risks

| Severity | Finding | Evidence / why it matters |
| --- | --- | --- |
| **Critical before multi-tenant launch** | Tenant ownership is not consistently checked in worker side effects | `Worker.process()` trusts `job.tenant_id` to make `AgentContext`, while `_succeeded`, `_blocked`, `_failed` reload `Article` using `db.get(Article,row.article_id)` without asserting `article.tenant_id == row.tenant_id` (`worker.py:107-120,148-185`). Publisher similarly loads publication/article/tenant by IDs (`agents/publisher.py`, `run_publish`). Tighten checks and database relationships before a tenant can submit or influence queued jobs. |
| **Critical before multi-tenant launch** | Environment integration secrets are shared fallback across tenants | `services/integrations.py:28-32,35-46` returns global settings credentials when no tenant-specific DB secret exists. `integration_config()` also falls back to global WordPress/webhook/TEN/LinkedIn config (`70-96`). A second tenant can silently use the first tenant’s deployment-wide publishing credential or endpoint. Remove tenant-shared secret fallbacks or explicitly designate a single platform-owned integration that cannot be selected by tenant workflows. |
| **High** | No durable, shared rate limiting; `X-Forwarded-For` trust can be spoofed/bypass IP limits | `core/deps.py:50-54` takes the first forwarded IP directly, and `ratelimit.py:1-40` stores counters only in process memory. Multi-process API instances do not share limits; a client-supplied forwarded header may influence login/setup rate limit keys unless the trusted proxy strips/rewrites it. Configure trusted proxy behavior and use shared limiter for internet-facing deployment. |
| **High** | DNS validation is not bound to the actual connection | `Fetcher.check_url()` resolves host and rejects private results (`fetcher.py:136-152`), then `_raw_get()` passes the hostname to HTTPX, which resolves again (`fetcher.py:239-249`). DNS rebinding between validation and connection can defeat the check. Pin validated addresses to the connection or enforce equivalent egress filtering at network layer; retain redirect revalidation. |
| **High** | Arbitrary outbound URLs make SSRF a cross-service boundary | Tenant admins can configure source URLs and integration destinations; manual topics accept links (`routers/feed.py`, `routers/articles.py`), and webhook/WordPress adapters make direct HTTP requests. Fetcher guard covers fetch operations, not automatically every adapter HTTP client. Validate target schemes/hosts and apply egress policy to every outbound connector. This is especially important when tenants are not fully trusted. |
| **High** | First-owner setup check is not concurrency-serialized | `/auth/setup` reads global user count, then inserts without a transaction lock/unique “first owner” constraint (`routers/auth.py:47-89`). Two simultaneous setup requests could both observe zero and create owners (using distinct emails). Restrict setup via one-time token/operator path or serialize setup transactionally. |
| **Medium** | Secret encryption key may be derived from app signing secret | If `TOKEN_ENCRYPTION_KEY` is empty, `_fernet()` derives it from `APP_SECRET_KEY` (`core/security.py:46-53`). Rotating APP_SECRET_KEY then prevents existing credentials from decrypting; no key ID/rotation workflow is present. Require a separate production key and define rotation/re-encryption. |
| **Medium** | Public health endpoint may reveal operational metadata | `main.py` excludes `/api/v1/health` from API request logging and tests confirm it is public (`tests/test_api.py:75-80`); health payload includes provider/base URL/model names and worker state (types in `apps/web/lib/types.ts`). Limit response to non-sensitive status publicly or require internal auth for details. |
| **Medium** | Product security controls are absent | No API keys/service accounts, tenant export/deletion lifecycle, data-retention policy UI, billing abuse limits, security event alerts, or RLS. These are missing rather than hidden in current code. |
| **Low / operational** | Security headers are minimal | `main.py:44-60` sets `nosniff`, same-origin referrer policy and frame denial, but no Content-Security-Policy or permissions policy. Caddy is the edge proxy; confirm headers and TLS policy at deployment. |

## Agent and workflow engine assessment

### Implemented and reusable

- Deterministic article state machine and orchestration (`apps/api/app/agents/state.py`, `orchestrator.py`) avoids free-running agent loops.
- Structured model outputs use Pydantic schema, JSON schema requests, repair attempts, run hashes, token/latency recording (`apps/api/app/agents/base.py`).
- Pipeline agents exist for discovery, research, writer, editor, SEO, critic, scheduler, publisher, distribution, crawl, maintenance and eval.
- Research fetches sources, extracts text, flags injection indicators, assembles evidence and refuses insufficient source coverage (`agents/research.py`, `services/extractor.py`, `services/sanitize.py`). Grounding tests include hallucination and fabricated-quote cases (`tests/test_grounding.py`).
- Job execution is retryable and observable, with status, event logs, worker heartbeat and failure paths.

### Limits for additional products

- “Agent” is currently a fixed Python module/job type, not an installable or tenant-configurable unit. Worker `_handle()` enumerates all handlers (`worker.py:37-92`); `queue/jobs.py:16-18` hard-codes accepted job types.
- Orchestration is the editorial article sequence, and schemas are article/research pack schemas (`packages/contracts/schemas/`). No generic workflow graph, trigger registry, customer-defined input/output schema, field-level evidence model or data change-review state exists.
- Agent tools are service calls in code, not an explicit tenant-scoped tool registry/capability policy. The existing deterministic approach is still the right safety pattern to extend: tool calls should stay in allowlisted code and validated state transitions.
- Model call logs record a `tenant_id`, provider, model, prompt version, hashes, output, tokens and latency, but no usage quota enforcement. Logging model outputs may store customer content in `ModelRun.output`; retention/access policy must be evaluated for customer contracts.
- Existing six content playbooks are not reusable education/news/data packs without implementing their domain schema, workflow, dashboard views and acceptance gates.

**Reuse:** agent context/provider contracts, structured output and repair handling, job lifecycle, state transition/audit patterns, prompt versioning, evidence pack style, and the current reviewer gate. Avoid replacing these with a general autonomous planner.

## Model hosting and provider assessment

- `apps/api/app/providers/base.py` defines the provider interface; `ollama.py` uses Ollama `/api/chat`, structured format and `/api/embed`; `openai_compat.py` supports compatible `/chat/completions` and embeddings; `mock.py` supports deterministic UI/eval runs; `registry.py` selects a process-wide provider and circuit breaker.
- Model settings per tenant are **model names and generation parameters**, not provider endpoints or credentials. `/settings/models` gets one global provider health and displays tenant agent overrides (`routers/settings.py:178-206`); `tenant_settings.agent_model()` falls back to global `MODEL_WRITER` (`services/tenant_settings.py:75-83`).
- Queue splits model work from IO and defaults to one model slot, appropriate for a small CPU instance. One Ollama service is configured with one loaded model and one parallel request in Compose (`docker-compose.yml` Ollama environment). This is a single-provider bottleneck and not model isolation by tenant.
- The Docker image is `ollama/ollama:latest` rather than a pinned version (`docker-compose.yml`), which reduces reproducibility. Compose does not define GPU reservation or a tested inference profile.
- Model token counts/latency are recorded when provider returns them; not every provider provides consistent accounting. No customer quota, prioritization by SLA or provider failover policy exists.

**Assessment:** model architecture can serve several low-volume tenants in a shared queue, but all use the same provider endpoint and constrained inference slots. Separate model hosts/providers by tenant only when contracts, privacy, or latency require it; first add configurable provider credential boundaries and concurrency/queue metering.

## Scraping and data acquisition assessment

- `Fetcher` supports bounded HTTP GET, redirect checks, DNS/public-IP validation, robots parser, cache and per-domain delay (`apps/api/app/services/fetcher.py:1-8,135-179,230-327`).
- `services/feeds.py` parses supported feed/data sources; `agents/discovery.py` ingests configured sources; `services/canonical.py`, `dedupe.py`, `entities.py`, `scoring.py` normalize/dedupe/score editorial candidates.
- `services/extractor.py` uses Trafilatura and readability fallback, detects paywall markers and prompt-injection strings. `agents/research.py` stores an evidence-oriented research pack, but fact provenance is article research rather than normalized multi-source entity history.
- `agents/crawl.py` crawls own/competitor sitemaps to produce SEO page inventory. It is not a generic web search engine or college directory collector.
- Robots behavior is not universal: research and inventory page fetches respect robots, while feeds, known APIs, discovery feeds and some search requests call fetch with `respect_robots=False`. This may be intentional for RSS/public API endpoints, but source policy is not stored/configurable enough to demonstrate customer-specific rights/terms compliance.
- No structured institution/program domain schema, per-field source/observed timestamp/confidence record, conflicting-fact reconciliation, change history, stale-field queue, change alerts, or college API/webhook output is implemented.

## SEO and publishing assessment

### SEO

`agents/seo.py` is useful and code-backed: derives keyword candidates, optionally queries autosuggest, asks the model for a constrained set of title/meta variants, then validates deterministic rules and builds slug/canonical/internal links/structured data. `services/seo_rules.py` contains deterministic checks. `agents/crawl.py` and `services/site_audit.py` inventory page metadata and identify issues. API pages expose audit, inventory refresh and article SEO editing; the dashboard has an SEO workspace.

This is **on-page SEO assistance**, not a ranking/traffic product. There is no verified Search Console/Analytics integration or search rank feed. Some global/default SEO behavior still points at TEN (`agents/seo.py` uses `ctx.settings.ten_site_url` when tenant brand lacks `site_url`; integrations also have global TEN defaults). A second tenant must explicitly configure its website and ensure no TEN default leaks into canonical URLs.

### Publishing

`apps/api/app/adapters/` implements export bundle, TEN static/SFTP, WordPress, webhook and LinkedIn; `agents/publisher.py` builds a publish context, checks article state/approved version, handles idempotent updates and records outcome. API tests verify review approval before schedule, duplicate scheduling idempotency and publish flow (`tests/test_api.py:155-169`).

Gaps: per-tenant credentials/endpoints are mixed with environment defaults; connector URL validation/egress isolation is not consistently centralized; generic rollback and external side-effect approval is not proven for every adapter; no catalog record API or customer-owned Next.js connector is available by default. Next.js can connect through a documented REST API/webhook; MCP is optional and absent in current code.

## Frontend and dashboard assessment

- The dashboard is a real Next app with query/mutation helpers, API client, typed response contracts, app navigation and task-specific pages (`apps/web/app/(app)/`, `components/shell.tsx`, `lib/api.ts`, `lib/hooks.ts`). It consumes live backend data rather than relying only on mock values; tests include API e2e and Playwright demo flow.
- `AppShell` displays `me.tenant.name`, slug and timezone, but there is no workspace selector or membership switcher (`apps/web/components/shell.tsx`). Sidebar items are statically enumerated for editorial tools.
- Settings has controls for tenant brand/general settings, models, integrations, prompts/persona, sources and evals. It is not a workflow pack marketplace/admin or tenant usage/permissions center.
- Layout falls back to an “Offline mode” demo identity if `/auth/me` errors (`apps/web/app/(app)/layout.tsx:9-26,28-49`). This appears intended to keep a local/demo shell available; it can also make API/auth outages look like an offline demo shell instead of a clear signed-out/error state. APIs remain protected server-side, but this behavior should be revisited before customer onboarding.
- No tenant creation, invitation, member management, pack selection, college catalog UI, custom data schema/table view, API credential management, usage dashboard, or external customer connection docs are present.

**Reuse:** shell, query/mutation patterns, typed API client, review queue, Studio, job stream, audit/health components and settings forms. Generalize navigation from tenant-enabled pack config instead of cloning a dashboard for each company.

## Deployment and infrastructure assessment

- `docker-compose.yml` runs Caddy, Next web, FastAPI, worker, Postgres 16 and optional Ollama. Only Caddy publishes public ports; named volumes cover DB, models, artifacts, cache, site and backups. Dev override exposes service ports only on loopback.
- API entrypoint runs migrations and bootstrap on API startup (`apps/api/docker-entrypoint.sh`); worker waits by Compose dependency on healthy API. API runs Uvicorn without an explicit worker count (one ASGI process per container); worker container has one worker process with asyncio model and IO lane tasks.
- Memory limits: Postgres 512 MiB, API 512 MiB, worker 768 MiB, web 384 MiB, Caddy 64 MiB. These sum to about 2.2 GiB excluding Ollama and OS, so model weights and runtime are not accounted within app caps. Actual throughput should be benchmarked; compose is not a tested 5–6 customer sizing claim.
- SQLAlchemy non-SQLite pool is `pool_size=10,max_overflow=10` (`apps/api/app/core/db.py:74-89`). If multiple API replicas are added, max DB connections multiply to 20 per replica, before workers/operations. Postgres has no connection pooler or managed-DB split in Compose.
- `ollama/ollama:latest` is unpinned. There are no resource limits for Ollama, GPU mapping, queue autoscaling, object storage, metrics backend or tenant-level deployment topology.
- Compose includes log rotation, health checks and persistent named volumes, but backup and restore are shell/runbook operations (`docs/runbook.md`, `scripts/backup.sh`, `scripts/restore_check.sh`), not observed automated drills in this audit. `backups` is a local Docker volume; offsite durability depends on configured `rclone` remote.
- `.env.example` documents numerous global settings. Current infrastructure is single app DB + shared file cache/artifact volumes; code often prefixes export paths, but the shared fetch cache keys only by URL (`fetcher.py:181-205`), not tenant. The fetched public response may be safe to share technically, but data classification/retention and tenant provenance are not represented in cache path.

**Scaling assessment:** for 5–6 small workflows, keep one control plane/database initially only after the isolation work; keep model inference on a separate host if it competes with DB/app RAM; add IO workers only after per-domain limits and fair job scheduling; use a dedicated tenant database/stack for contractual isolation or unusually high load. The exact VPS must be selected from measured job volume and queue delay, not “agent count.”

## Critical security and architectural risks

1. **Do not onboard a second paid tenant on the assumption that `tenant_id` alone guarantees isolation.** A lot is scoped well at the API layer, but no RLS, incomplete relational constraints, missing multi-tenant user context, and worker trust in foreign IDs remain.
2. **Remove ambiguous global secrets for customer connectors.** Global fallback credentials can make a tenant appear configured or publish using another organization’s account. Tenant-owned credentials should be explicitly tenant-owned; environment secrets should be reserved for platform-only operations and never used as implicit tenant connector fallback.
3. **Harden the outbound request boundary.** Pin fetch DNS resolution; restrict network egress; centralize URL validation for topic/source/SEO/adapters; reject private destinations for tenant-configured webhooks and CMS URLs unless explicitly supported through a secure private connector.
4. **Use trusted proxy IP handling and shared rate limiting.** The limiter is per Python process and forwarded IP trust is implicit. This is not enough for multiple API replicas or hostile internet traffic.
5. **Enforce tenant consistency in background jobs.** Validate job tenant against every article/publication/social/source/tenant row before access and before side effects. Consider compound FKs and job payload schemas.
6. **Prevent queue monopolization.** A single customer can consume all model/IO slots, increase other tenants’ staleness, and monopolize priority. Add tenant fair scheduling, concurrency quotas, queue age SLOs and capacity metering.
7. **Separate platform defaults from tenant config.** TEN domains, persona names, routes, LinkedIn org values, and environment connector fallbacks need to be explicit “default template” values, not invisible customer defaults.
8. **Add predictable secret rotation, data retention, export/delete and audit access controls.** These are essential operational features for real independent companies, not optional UI polish.
9. **Fix schema/product mismatch before college workflow.** SEO `SitePage` rows are page inventory; don’t overload them as institution/program facts. Introduce versioned institution/program records with per-field evidence and change records.

## Technical debt and architectural risks

- Global settings/provider singleton and global filesystem roots mix application configuration with tenant configuration (`config.py`, provider registry, integration config, cache paths).
- `Tenant.settings` JSON enables rapid TEN tuning but lacks typed/versioned schema migration and validation strategy for product packs.
- Fixed worker type list and `if` dispatch make new workflow packs code deployments; acceptable for early product, but pack registration and UI visibility need one authoritative registry.
- Queue dedupe for jobs without article IDs scans active jobs and compares a JSON payload key in Python (`queue/jobs.py:75-86`), which may become expensive as queue depth grows. Claim index omits tenant and lane/type leading components; benchmark and index from query plan before volume grows.
- Generic errors/logs can include provider, connector, or source details; structured logs include tenant slug/job ID but redaction policy is not explicit. Avoid logging secret-bearing URLs/tokens.
- Current “realtime” is scheduled/discovery polling (worker cadence every 5 minutes, per tenant interval setting) rather than push/source events; expose freshness as measured polling/last success.
- SEO/site crawl is designed for TEN’s pages and config, not arbitrary industries. Tenant `site_url` and route/playbook mapping need refactor to remove TEN assumptions.
- Tests cover many single-tenant workflows and some security controls, but do not include adversarial cross-tenant APIs/jobs/files/integrations or workload/fairness/connection-pool tests.
- No explicit deployment version pinning for Caddy/Postgres? Postgres is major-pinned `16-alpine`, Caddy is `2-alpine`, Ollama is `latest`; lock model artifacts/provider API versions in release process.

## Existing code to reuse

| Product need | Reuse these existing modules | Extension boundary |
| --- | --- | --- |
| Auth and roles | `apps/api/app/core/security.py`, `core/deps.py`, `routers/auth.py`, `models/tenancy.py` | Introduce memberships, tenant context selection, invitation/service accounts, trusted proxy and shared rate limits. Preserve password/session primitives. |
| Tenant-scoped CRUD | `routers/common.py::owned`, tenant-filtered routers, ORM models | Harden common query patterns and parent consistency; add RLS/composite FKs and cross-tenant tests. |
| Durable async work | `queue/jobs.py`, `worker.py`, `models/ops.py` | Preserve queue/retries/heartbeat; add tenant fairness, lane quotas, typed workflow dispatch and ownership checks. |
| Deterministic workflow | `agents/state.py`, `agents/orchestrator.py` | Generalize through versioned workflow definitions while keeping deterministic code-driven transitions. Do not add an unconstrained LLM planner. |
| Model calls | `providers/base.py`, `ollama.py`, `openai_compat.py`, `registry.py`, `agents/base.py` | Add tenant-scoped provider/config/secret reference, budgets, metering, model worker pool policy. |
| Scraping and extraction | `services/fetcher.py`, `extractor.py`, `sanitize.py`, `canonical.py`, `feeds.py` | Improve DNS pinning and egress; add approved source policy and typed domain extractors/evidence records. |
| Discovery/dedupe | `agents/discovery.py`, `services/scoring.py`, `dedupe.py`, `entities.py` | Reuse for source ingestion where useful; add education-specific entity resolution and update detection separately. |
| Prompt/style controls | `services/prompts.py`, `models/tenancy.py::PromptVersion`, `config/tenants/ten.json` | Make pack prompts/schema versioned and tenant-configured; replace fixed TEN persona fallback for other brands. |
| SEO | `agents/seo.py`, `services/seo_rules.py`, `site_audit.py`, `sitemap.py`, `agents/crawl.py` | Keep deterministic validators; make site and route config genuinely tenant-specific; add no ranking guarantees. |
| Publish/connectors | `adapters/base.py`, `export_bundle.py`, `ten_static.py`, `wordpress.py`, `webhook.py`, `linkedin.py`, `agents/publisher.py` | Retain adapter contract and idempotency; isolate secrets, validate destinations, add versioned public API/webhook delivery. |
| Dashboard | `apps/web/components/shell.tsx`, `lib/api.ts`, `lib/hooks.ts`, pages/components under `apps/web/app/(app)` | Keep query/mutation, review, Studio and job UX; add workspace/pack-driven nav and data views rather than forks. |
| Deployment | `docker-compose.yml`, Dockerfiles, `docs/runbook.md`, backup/restore scripts | Pin images, split app/model capacity, tune DB pools, add metrics and connection/fairness benchmarks. |

## Recommended implementation order

### Gate 0 — define the pilot and scope

Choose one customer workflow and a bounded pilot. Write supported sources/rights, output schema, freshness interval, required evidence, expected volumes, approval points and acceptance thresholds. Avoid building a generic “all agents” marketplace before one second workflow proves the extension shape.

### Gate 1 — prove tenant isolation first

Seed a second tenant and users in test fixtures; add cross-tenant HTTP and worker mismatch cases. Fix every route/job path found by those tests. Add database consistency constraints/RLS according to migration plan. Ensure artifacts, exports, cache policy, logs and integration keys have explicit tenant behavior.

### Gate 2 — implement actual company membership/workspaces

Add user-tenant membership and role model, login/workspace selection, invite flow, tenant create/onboarding/suspend lifecycle and tenant admin pages. Ensure same email can belong to multiple companies without ambiguous login. Remove instance-first setup assumptions for SaaS while preserving a secure single-owner self-host setup if needed.

### Gate 3 — make config and connectors tenant-owned

Separate platform settings from tenant settings. Remove implicit shared ENV connector fallbacks, add credential scoping/rotation and outbound URL validation. Add typed versioning for workflow pack config and per-tenant model provider selection only if product needs it.

### Gate 4 — add shared capacity controls

Add fair tenant scheduling, per-lane concurrency and quotas, queue-age telemetry, fetch/model/storage usage, and limits. Benchmark a representative two-tenant mixed workload before changing compose host sizes or selling a throughput target.

### Gate 5 — build the narrow vertical slice

Implement the college pilot as its own versioned schema and workflow: institution/program records, field-level evidence/observed timestamps, source allowlist, extraction, reconciliation, human review of conflicts, freshness status, customer view and a documented API/export. Reuse fetcher, structured model call, job queue, audit, and UI primitives.

### Gate 6 — expand SEO/publishing APIs and customer workflows

Make SEO site configuration tenant-specific, add required API/webhook contracts and credentials, and then onboard the next workflow only when its metrics/security requirements are clear. Add billing only after metering is dependable.

## First five development tasks

These are the first engineering tasks after the audit is reviewed. Task 1 is foundational; the later tasks depend on its test tenant fixtures and isolation findings.

| # | Task | Dependencies | Acceptance criteria |
| --- | --- | --- | --- |
| 1 | **Add a two-tenant isolation test harness and inventory all access paths.** Create fixtures for TEN + a second tenant with overlapping email, sources, articles, secrets and jobs; test every list/detail/mutation/search/export endpoint and background path using foreign IDs. Include a job whose `tenant_id` disagrees with its `article_id`/publication ID. | None. Do not change production behavior until failures identify exact boundaries. | Tests prove tenant A cannot read/update tenant B records; worker rejects mismatched job/entity ownership before any state change or external call; same email membership scenario has explicit expected behavior; tests cover source/SEO/publishing/settings/job events and files. Existing single-tenant tests remain valid. |
| 2 | **Close tenant consistency gaps in schema and worker operations.** Add validated job payload/entity ownership checks and plan migration for composite tenant FKs/RLS where applicable; review child entities and `tenant_id` FKs; update migration assertions to include constraints/indexes. | Task 1 findings and the agreed tenancy design. | Every worker loads entities through tenant-consistent selectors; mismatched job/entity relationships fail closed and are audited; database prevents supported cross-tenant parent references; migration test asserts table, column, index, unique and FK invariants; RLS is enabled/tested if selected. |
| 3 | **Replace single-tenant user linkage with tenant memberships/workspace selection.** Add membership model and current tenant context, tenant-aware sign-in selection, invite flow and workspace selector, keeping owner/editor/reviewer permissions. | Task 1 harness; schema design from Task 2. | A user can belong to two tenants and switch between them; each request uses authorized active membership; no membership means 403/404; login with duplicate email is unambiguous; UI displays active workspace and no tenant-scoped response crosses on switch; setup/onboarding race is prevented. |
| 4 | **Eliminate shared connector credential fallbacks and harden outbound destinations.** Make customer integrations require tenant-owned configuration; keep platform-only secrets separate; validate webhook/CMS/source URLs and all outbound clients; pin fetch DNS to validated addresses or enforce equivalent egress controls. | Tenant membership model and isolation tests (Tasks 1–3). | Tenant with no connector credential reports unconfigured and cannot publish using another tenant’s environment secret; secret values never appear in API/logs; private/loopback/link-local/metadata endpoints are rejected for every outbound connector; DNS rebinding and redirect behavior is covered by deterministic tests; key rotation path is documented and verified. |
| 5 | **Build the college information pilot as a workflow pack vertical slice.** Define its schema/source policy and implement institution/program records, evidence fields, refresh jobs, conflict review, freshness status, customer read API/export and first dashboard view. | Tasks 1–4; pilot customer requirements/source approvals. | Each displayed field has source URL, observed timestamp and status/confidence; source fetch follows configured policy; conflicting or stale values are visible for review; accepted data exports through documented versioned API/CSV/webhook; representative pilot meets agreed accuracy/freshness/latency targets; workflow uses existing queue/provider/fetcher/audit primitives rather than a separate fork. |

## Audit boundaries and evidence notes

- This audit inspects repository code, schema, migrations, tests, configuration and docs. It does not inspect live VPS/network settings, deployed production databases, customer contracts, current provider account controls or DNS/proxy behavior outside the repository.
- “Security issue” identifies a code/config risk or missing control from visible evidence; operational exploitability depends on actual deployment trust boundaries.
- Capacity sizing is intentionally not stated as a guarantee. The existing Compose resource limits and worker concurrency are factual configuration; real throughput requires representative load measurement.
- Current test coverage is evidence that specific behaviors are exercised; it is not proof that every relevant path is covered. In particular, no cross-tenant test names exist in the current test inventory.
