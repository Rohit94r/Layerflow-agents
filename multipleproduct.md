# LayerFlow as a multi-company agent product

**Purpose:** define how this repo can grow from the TEN content engine into a product that serves several companies, each with its own dashboard, agents, data, integrations, and publishing rules.

**Current state:** this is a product direction and implementation plan, not a claim that all of these capabilities already exist. The repo already has tenant-scoped records, a job queue, deterministic agent orchestration, Ollama and OpenAI-compatible model providers, source fetching, SEO tooling, and publishing adapters. The admin UI and onboarding are still single-tenant, and the existing workflow is editorial-first.

## 1. Product definition

Build one configurable **agent operations platform**. Each customer gets a private workspace and selects the workflows they need. LayerFlow owns the shared runtime, job system, model and tool interfaces, security, billing/usage controls, and deployment operations. A customer's agents are configured compositions of reusable capabilities, not a separately forked codebase.

Examples of customer solutions:

| Customer need | Workflow pack | Typical outputs |
| --- | --- | --- |
| College discovery site similar to CollegeDunia | Education research and catalog | College/program records, verified facts, source links, change alerts, SEO pages |
| News or business blog | Editorial publishing | News discovery, evidence pack, draft, SEO metadata, approval, publish |
| SEO service or marketing team | Site audit and content optimization | Crawl inventory, technical/content issues, prioritized fixes, optimized drafts |
| Research/data team | Web research and monitoring | Structured records, source evidence, scheduled refreshes, API/webhook delivery |

Do not describe the product as “agents can scrape anything and publish it.” Describe concrete workflows, supported sources, freshness targets, review gates, and the systems the product can write to.

## 2. What each company gets

Each company (tenant) should have:

- A dedicated workspace URL or tenant selector, with tenant-scoped users, roles, settings, activity, and audit history.
- Its own brand, domains, timezone, locale, voice, templates, SEO rules, allowed sources, content/data schemas, and retention policy.
- Only the workflow packs and agents it purchased, with configurable schedules, triggers, approval steps, and destinations.
- Its own integration credentials, encrypted at rest; credentials must never be shared between tenants or shown after saving.
- A usage view: jobs, model time/tokens where available, pages fetched, storage, errors, queue delay, and configured limits.
- A clear export path for its records and generated content.

The dashboard can share the same application code while presenting each tenant's own navigation, branding, workflows, data, and actions. Do not create a code fork or separate hard-coded dashboard per customer.

## 3. Product layers

Keep these layers distinct so new customer projects do not turn into one-off rewrites:

1. **Platform core:** login, tenant isolation, roles, audit log, job queue, retries, schedules, notifications, usage limits, secrets, observability, backups.
2. **Agent runtime:** deterministic workflow/state machine, model provider interface, tool registry, structured inputs/outputs, approval and retry policies.
3. **Reusable capabilities:** fetch and extract, sitemap crawl, RSS/source discovery, entity matching, deduplication, evidence storage, SEO checks, writing, image metadata, export, webhook/API delivery.
4. **Workflow packs:** education catalog, news/editorial, SEO audit, research monitoring. A pack defines stages, schemas, prompts/rules, tools, UI views, and acceptance criteria.
5. **Tenant configuration:** brand voice, allowed domains, watchlists, schedules, schema fields, model selection, approval policy, publishing destinations.
6. **Customer surface:** branded dashboard, search/filtering, editors, record detail, status history, alerts, API/MCP connection instructions.

Treat agent definitions as versioned configuration plus code-backed tools. The model may propose structured content; application code validates it and decides what action is allowed. Never let model text directly execute arbitrary shell commands, browser actions, SQL, or publishing.

## 4. College discovery example

The customer asks for college and program information that stays useful and current. Build it as an evidence-backed data pipeline:

1. **Source registry:** approved college sites, official admissions pages, government/accreditor datasets, and customer-provided sources. Track owner, allowed fetch frequency, terms/robots status, last success, and contact details.
2. **Discovery:** seed from official directories/sitemaps, search integrations where permitted, and submitted URLs. Normalize and deduplicate domains/pages.
3. **Fetch and extract:** obey robots.txt and site terms, rate-limit by domain, identify the page type, extract only public information, and keep the original URL plus fetch time.
4. **Structured records:** map findings into a versioned schema such as institution, campus, program, degree, duration, fees, eligibility, application dates, accreditation, location, and source evidence. Each value should carry its source, observed date, and confidence/status.
5. **Verify and reconcile:** compare new observations with current records; flag conflicts, missing evidence, stale values, or large changes for a person to review. “Real time” should mean a stated refresh interval and change alert, not a promise that every source is continuously live.
6. **Deliver:** approved records can be browsed in the customer dashboard, exported, or sent to their website through a documented API/webhook/CMS connector. SEO page generation is a separate workflow that uses approved records only.

Do not treat a generated fact as verified because an LLM is confident. Preserve source evidence and update history. Start with a narrow set of official domains and fields; expand coverage after measuring extraction accuracy and operating cost.

## 5. Workflow packs and customer-specific agents

For every proposed agent, write a one-page specification before implementation:

| Field | Required decision |
| --- | --- |
| Customer outcome | What task or measurable result does it support? |
| Trigger | Manual, schedule, event/webhook, or upstream job? |
| Inputs | Which tenant records, URLs, files, or integration data? |
| Tools | Explicit allowlist of fetchers, database operations, or connectors |
| Output schema | Validated JSON/records/documents and required provenance |
| Side effects | None, draft only, or a narrowly defined external action |
| Approval | Which human role must approve each external write/publish? |
| Failure policy | Retry rules, timeout, rate limit, dead-letter state, recovery action |
| Quality measure | Accuracy, evidence coverage, freshness, latency, or acceptance rate |
| Resource budget | Expected fetch volume, model choice, max context, concurrency |

Prefer shared stages and tools with pack-specific schemas/rules. Create a new service only when it needs a genuinely different scaling or security boundary. Do not solve every customer request with a new always-on “agent”; most agents are queued jobs and can share a worker pool.

## 6. Multi-tenant architecture changes

The accepted ADR-006 is a strong starting point: business data already carries a tenant scope and the UI is currently single-tenant. Productizing it requires closing the rest of the isolation boundary.

### Must-have before onboarding a second paid company

- Tenant-aware login/session and membership model; one user may belong to multiple tenants with an explicit active workspace.
- Authorization checked on every API request and background job. A job's tenant comes from its persisted record, never a user/model supplied tenant ID.
- Audit all queries, uniqueness constraints, object paths, caches, logs, exports, and integration lookups for tenant scoping.
- Add tenant-scoped tests for cross-tenant reads, writes, search, job execution, files, and connector credentials. Consider PostgreSQL row-level security as defense in depth.
- Add tenant admin/member/editor/reviewer roles and an owner-only platform operations role.
- Store agent packs, schemas, prompt versions, source configs, model preferences, and publishing integrations per tenant.
- Add migration and onboarding flows, tenant suspension/deletion, export, and backup/restore policy.

Keep a shared Postgres cluster and schema at first, with `tenant_id` indexes and strict application scoping. For larger or contractually sensitive customers, offer a dedicated database/deployment boundary later. Never imply logical tenant separation is a dedicated infrastructure boundary.

### Dashboard and API

Add a workspace selector and onboarding flow, then render enabled packs from tenant configuration. APIs should expose stable, documented tenant-scoped resources and webhook events. Support API keys/service accounts with rotation, scopes, last-used time, and revocation. MCP can be an optional connector surface, but a normal authenticated REST API and webhooks should remain the dependable integration path. Do not build an MCP integration just because a customer's site uses Next.js; a Next.js app can call the REST API or receive a webhook.

## 7. Scraping, data and freshness rules

- Prefer official APIs, public datasets, RSS, sitemaps, and customer-provided feeds before HTML crawling.
- Fetch only public pages that the customer is authorized to collect. Respect robots directives, site terms, copyright, rate limits, and personal-data requirements; do not bypass logins, paywalls, CAPTCHAs, or access controls.
- Give each source a crawl policy, per-domain concurrency and delay, cache/conditional requests, retry backoff, and an emergency disable switch.
- Record canonical URL, source/domain, fetched/observed timestamps, HTTP status, parser/schema version, and provenance for extracted fields.
- Keep raw HTML only when necessary, with a documented retention period; store normalized facts and evidence references separately.
- Crawl jobs should be queue-limited and resumable. A source failure must not block unrelated tenants or workflows.
- Make “freshness” explicit in product settings (for example, daily/weekly/on demand), and display the last successful refresh and stale state to users.

## 8. SEO and publishing product

Reuse the existing SEO agent and site-audit capabilities, but define customer-specific scope. Useful modules include sitemap and page inventory, broken metadata/canonical/schema checks, internal link checks, duplicate-title/content flags, structured-data validation, content briefs, and SEO fields for approved pages. For college pages, generate from validated records and show which fields support each claim.

Do not promise search ranking, traffic growth, keyword volume accuracy, or “automatic SEO improvement.” Those depend on search engines, competition, authority, and customer implementation. Report checks performed and changes shipped. External publishing remains draft/review first and uses idempotent connectors with rollback/history.

## 9. VPS and capacity: planning tiers

Exact sizing depends on job volume, model, context size, crawl concurrency, and retention. Measure a representative workflow before selling a throughput promise. Keep model inference in its own capacity lane: the model, not the number of named agents, is usually the main RAM/latency cost. The estimates below are starting points, not guarantees.

| Stage | App/database host | Model host | Appropriate use |
| --- | --- | --- | --- |
| Prototype / one pilot | 4 vCPU, 8 GB RAM, 80–160 GB SSD | Same host with a small quantized model only if memory permits; otherwise separate host | Low-volume trial, one model job at a time |
| Early production, 5–6 small customer workflows | 4–8 vCPU, 16 GB RAM, 160–300 GB SSD, monitored backups | Separate 16–32 GB RAM CPU model host or GPU host; 1–2 inference slots based on benchmark | Several tenants, moderate crawling, queued generation; no hard real-time inference promise |
| Higher throughput / stronger quality | 8+ vCPU, 16–32 GB RAM app host; managed/dedicated Postgres considered as load grows | GPU with enough VRAM for chosen model, or multiple isolated model workers | Parallel generation and tighter latency targets |

These ranges include the application, database, web/API, and ordinary workers; they do not include large model weights on disk or heavy browser rendering. The existing compose limits (API, web, worker, Postgres) are sized for the current single-tenant app and need load testing before increasing. A 7B/8B quantized model typically needs roughly 8–12 GB of available memory including runtime/context overhead; do not assume all 8 GB of a VPS can be assigned to Ollama. GPU VRAM requirements vary by model/quantization/context and must be benchmarked.

For six customer projects, do **not** automatically buy six VPSs. Start with one shared app/database deployment and queued workers if isolation and contracts permit. Keep Ollama/model inference on a separate machine/service so model memory does not starve Postgres. Add worker replicas for IO-heavy crawling; add model capacity only when measured queue delay requires it. Move a tenant to a dedicated deployment for contractual isolation, custom network access, unusual load, or a customer-funded SLA.

Capacity planning inputs to record per tenant: active sources, fetches/day, pages extracted/day, scheduled runs, generated drafts/day, average input/output tokens, average model seconds, maximum queue delay, stored evidence size, and retention. Use these measurements to set quotas and the next scaling step.

## 10. Recommended build order

### Phase A — prove a second workflow (before broad multi-company sales)

1. Keep TEN as the reference tenant and finish its current workflow.
2. Select one second customer problem, preferably a narrow college-information pilot with a small, approved source list and a few high-value fields.
3. Write schemas, source policy, evidence rules, acceptance metrics, and handoff format with that customer.
4. Implement the vertical slice using the existing queue, tenant config, fetch/extract services, and dashboard patterns.
5. Measure field accuracy, evidence coverage, freshness, job latency, and cost on real pilot data; fix the workflow before broadening scope.

### Phase B — productize tenant access

1. Implement memberships/roles, tenant switching, tenant onboarding, and customer admin settings.
2. Audit and verify tenant isolation across HTTP, workers, files, caches, integrations, logs, and exports.
3. Add pack enablement, source management, job/usage pages, API credentials, webhook configuration, and tenant-level limits.
4. Add operational support for backups, tenant export/deletion, alerts, rate limits, and incident investigation.

### Phase C — scale safely

1. Separate IO workers from model workers and set concurrency per queue lane.
2. Benchmark one representative job and a mixed multi-tenant load; record memory, CPU, model latency, queue delay, and DB load.
3. Add worker replicas, model hosts, or dedicated tenant deployments based on observed bottlenecks.
4. Add usage-based plans only after metering is reliable; include storage, fetch volume, and inference in limits/pricing.

## 11. Decisions to make per new customer

Before promising a delivery date, capture: tenant owner and users; exact workflow/outcome; permitted sources and data rights; required fields/schema; refresh target; expected volume; target CMS/database/API; approval policy; required isolation/security terms; language/region; model-quality and latency expectations; hosting responsibility; retention/export requirements; success metric; support/SLA expectations.

If any external write or public publish is involved, start with a preview/draft and a human approval step. Remove approval only after the customer explicitly accepts the operational and factual risk and the workflow has a measurable quality record.

## 12. Definition of a product-ready second tenant

- A tenant admin can create a workspace, invite users, configure a workflow pack, and connect a destination without code changes.
- The second tenant cannot access TEN data through the dashboard, API, worker, search, files, logs, or exports.
- Every automated output has status, source evidence, timestamps, and a visible failure/retry path.
- The customer can configure source allowlists, schedules, freshness target, approvals, and destination.
- API/webhook contracts are documented and versioned; secrets can be rotated and revoked.
- Usage and queue health are visible, and limits prevent one tenant from overwhelming other tenants.
- A benchmark documents capacity for the agreed workload; deployment and recovery instructions are current.
- Product language promises the measured workflow and coverage, not generic autonomous agents, perfect scraping, or guaranteed SEO rankings.

## 13. Relationship to existing docs

- [README.md](./README.md) describes the current engine and TEN-first pipeline.
- [plan.md](./plan.md) remains the implementation plan for the current TEN workflow and its sizing assumptions.
- [ADR-006](./docs/decisions/ADR-006-tenant-scoped-data.md) records the existing tenant-data decision and Phase 9 UI boundary; revise it when multi-tenant onboarding becomes active scope.
- [docs/runbook.md](./docs/runbook.md) covers the current single-stack deployment and split model host.

Use this file for product direction across customers. Update the plan and ADRs when a specific phase is accepted and implemented; keep current-state claims accurate.
