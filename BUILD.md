# LayerFlow --- Universal Multi-Tenant AI Agent Platform

## End-to-end product, architecture, audit and implementation build plan

**Document type:** Master build specification\
**Product:** LayerFlow\
**Target:** A reusable platform that powers independent client products,
dashboards, agents, workflows, automations and integrations\
**Implementation structure:** Three major phases with explicit gates and
acceptance criteria\
**Source basis:** Existing `multipleproduct.md` product direction and
`CURRENT_STATE_AUDIT.md` repository audit dated 10 November 2026

------------------------------------------------------------------------

# 0. Executive direction

LayerFlow should evolve from its current TEN-first editorial/content
operations application into a **domain-agnostic, multi-tenant agent
operations platform**.

The platform must let different companies use the same shared
infrastructure while having their own: - Workspace, users, roles and
permissions. - Dashboard navigation and branding. - Agents, tools and
workflows. - Data, files, knowledge bases and source registries. -
Model/provider configuration and budgets. - Integrations, credentials
and destinations. - Schedules, triggers, approvals and publishing
rules. - Usage, logs, audit history and exports.

A new customer must not require a fork of the LayerFlow backend.
Customer-specific behaviour should be delivered through reusable
capabilities, versioned workflow packs, typed configuration, approved
integrations and controlled extensions.

Examples such as college discovery, executive editorial, news/blog
automation, SEO, teaching institutes, CRM, customer support, research,
lead operations and data monitoring are **examples only**. They are not
the limits of the product. The architecture must be extensible to new
domains.

## 0.1 Product principle

**One platform, many independent workspaces, configurable workflows,
reusable agents and controlled tools.**

Do not build one giant autonomous agent that can do anything. Build a
deterministic and observable execution platform in which models can
propose structured outputs, while application code enforces permissions,
validates data and controls side effects.

## 0.2 Important distinction: agent vs workflow vs automation

-   **Agent:** A configured task capability with instructions, model
    policy, input/output schema and an allowlist of tools.
-   **Tool:** A narrowly scoped operation such as fetch URL, search
    approved sources, query a tenant knowledge base, create a draft,
    update a record or send a webhook.
-   **Workflow:** A versioned sequence/graph of steps, conditions,
    retries and approval checkpoints. Steps can call agents, tools or
    deterministic code.
-   **Automation:** A workflow plus a trigger, schedule, scope, limits,
    destination and execution policy.
-   **Workflow pack:** A reusable, versioned bundle of schemas, workflow
    templates, agent configurations, tools, dashboard views and
    acceptance tests for a business outcome.
-   **Tenant/workspace:** A company/customer's isolated configuration,
    users, data, credentials, executions and usage.

A teaching institute asking for daily enquiry follow-up, lead
qualification, class reminders or student attendance automation should
be configured as a tenant workflow using CRM, messaging, calendar and
database tools. It should not require a new LayerFlow backend.

------------------------------------------------------------------------

# 1. Existing repository: verified starting point

The current audit describes LayerFlow as a substantially implemented
single-tenant editorial/content operations application for TEN.

## 1.1 Existing capabilities to preserve and extend

The audit reports existing code for: - Next.js dashboard and FastAPI
API. - PostgreSQL/SQLite ORM models and Alembic migrations. -
Cookie-session authentication and role checks. - Tenant-scoped primary
records. - PostgreSQL table-backed durable queue with retries and
stale-job recovery. - Deterministic editorial orchestration and article
state transitions. - Discovery, research, writer, editor, SEO, critic,
scheduler, publisher and distribution agents. - Ollama and
OpenAI-compatible provider interfaces. - Structured model output,
Pydantic schemas, repair handling and model-run records. - Source
fetching, extraction, feed parsing, deduplication and evidence-oriented
research packs. - SEO checks, sitemap/site audit and publishing
adapters. - Human approval for article publishing. - Docker Compose
deployment with Caddy, Next.js, FastAPI, worker, Postgres and optional
Ollama.

**Preservation rule:** Do not rewrite the TEN engine or replace
deterministic workflow controls with an unconstrained autonomous
planner. Reuse current queue, state transition, provider, fetcher,
extraction, audit, prompt, adapter and dashboard patterns where
appropriate.

## 1.2 Existing limitations and risks to resolve

The audit also reports: - User belongs to one tenant only; no
multi-tenant membership or workspace switching. - Login uses global
email lookup and becomes ambiguous if the same email belongs to multiple
tenants. - No tenant onboarding/invitation/customer lifecycle. - No
database row-level security or composite tenant-consistent foreign
keys. - Worker paths do not consistently verify that every loaded entity
belongs to the job tenant. - Global environment integration secrets can
be inherited as tenant connector fallbacks. - Outbound URL validation
and DNS validation need hardening. - Rate limiting is process-local and
proxy IP trust needs explicit configuration. - Queue scheduling has no
tenant fairness or per-tenant quotas. - Agent dispatch is a fixed
job-type `if` chain. - Current orchestration is editorial-specific, not
a generic workflow runtime. - No workflow-pack registry or tenant pack
enablement. - Model provider selection is process/global rather than
independently credentialed per tenant. - No reliable per-tenant usage
metering, quotas or billing. - Dashboard navigation is
editorial-specific. - No generic institution/program catalogue or
field-level evidence/reconciliation workflow. - Existing Compose setup
and resource caps are a single-instance baseline, not a demonstrated
5--6 customer capacity guarantee.

Treat the audit as a code-evidence baseline, not a guarantee that live
deployment configuration has the same properties. Re-audit current code
and deployed infrastructure before production changes.

------------------------------------------------------------------------

# 2. Target end-state architecture

``` text
                         LAYERFLOW PLATFORM
┌──────────────────────────────────────────────────────────────────────┐
│                         CUSTOMER SURFACES                            │
│                                                                      │
│  Client's Next.js app   LayerFlow workspace   External product/API   │
│  Client's admin UI      Platform operator     MCP / webhooks         │
└───────────────────────────────┬──────────────────────────────────────┘
                                │ HTTPS
                                ▼
┌──────────────────────────────────────────────────────────────────────┐
│                     CONTROL PLANE — FASTAPI                          │
│                                                                      │
│ Auth / memberships / tenant context / RBAC / API keys                │
│ Tenant onboarding / plans / quotas / audit / secrets                 │
│ Agent registry / tool registry / workflow registry / pack registry   │
│ Schedules / triggers / integrations / usage / customer APIs         │
└───────────────────────────────┬──────────────────────────────────────┘
                                │ validated run request
                                ▼
┌──────────────────────────────────────────────────────────────────────┐
│                   EXECUTION PLANE — ASYNC                            │
│                                                                      │
│ Workflow state machine / run planner / queue / scheduler             │
│ Retry / timeout / cancellation / approval / idempotency              │
│ Tenant fair scheduling / concurrency and resource quotas             │
└───────────────────────────────┬──────────────────────────────────────┘
                                │
               ┌────────────────┼─────────────────┐
               ▼                ▼                 ▼
       ┌──────────────┐ ┌──────────────┐ ┌────────────────┐
       │ IO workers   │ │ AI workers   │ │ Integration    │
       │ browser      │ │ model calls  │ │ workers        │
       │ fetch/parse  │ │ RAG/extract  │ │ CRM/CMS/email  │
       │ crawl/sync   │ │ classify     │ │ calendar/other │
       └──────┬───────┘ └──────┬───────┘ └───────┬────────┘
              └────────────────┼─────────────────┘
                               ▼
┌──────────────────────────────────────────────────────────────────────┐
│                       REUSABLE CAPABILITIES                          │
│                                                                      │
│ Research | Browser | Scraping | Extraction | RAG | Data validation    │
│ Content | SEO | CRM | Messaging | Calendar | Documents | Publishing   │
│ API connectors | MCP adapters | Notifications | Reporting            │
└───────────────────────────────┬──────────────────────────────────────┘
                                ▼
┌──────────────────────────────────────────────────────────────────────┐
│                         DATA SERVICES                                │
│ PostgreSQL | Redis | Object storage | Vector search | Logs/metrics   │
│ Tenant-scoped records, evidence, secrets references and audit events │
└──────────────────────────────────────────────────────────────────────┘

MODEL PLANE (separate capacity lane)
Hosted model APIs / local Ollama or vLLM / GPU inference workers
```

## 2.1 Control plane

Manages who can use the platform and what they are allowed to
configure: - Tenants and workspaces. - Users, memberships, invitations
and roles. - Agent and tool definitions. - Workflow and pack versions. -
Credentials and integrations. - Schedules, triggers and quotas. - Usage,
billing-ready metering and audit logs.

## 2.2 Execution plane

Runs work asynchronously: - Creates workflow runs. - Resolves versioned
workflow definitions. - Validates input schemas and tenant
permissions. - Enqueues step jobs. - Applies retries, timeouts and
cancellation. - Waits for human approval where required. - Records
output, provenance, usage and state transitions.

Never hold an HTTP request open for a long-running scrape, research or
generation task.

## 2.3 Model plane

The model plane is independent from the application plane: - Supports
external provider APIs and self-hosted models. - Routes tasks to
permitted models. - Enforces tenant/provider/model policy. - Limits
concurrency, context size, tokens and spend. - Records model, latency
and token usage where available. - Has its own capacity and monitoring.

Do not assume a CPU-only VPS can provide fast, high-concurrency model
inference.

------------------------------------------------------------------------

# 3. Three-phase delivery strategy

The full build is divided into three major phases. Each phase has a
release gate. Do not skip a gate because the next feature looks
exciting.

# PHASE 1 --- Secure multi-tenant foundation and production hardening

**Outcome:** Existing TEN product continues working, and LayerFlow can
safely host a second independent company in a controlled pilot.

This phase is primarily about audit, security, tenant identity, reliable
infrastructure and capacity controls. Do not build the visual agent
marketplace first.

## 1A. Audit and baseline

1.  Read the product brief and current-state audit.
2.  Verify every audit claim against the current repository before
    editing.
3.  Map request flow, auth flow, database relationships, queue flow,
    worker side effects, integrations, filesystem/cache paths and Docker
    services.
4.  Record current test results and baseline performance.
5.  Identify migrations and backward-compatibility requirements.
6.  Create a staging environment and safe test data.
7.  Confirm backup and restore procedure before schema changes.

**Deliverable:** `docs/audits/BASELINE_AUDIT.md` with current code
references, test baseline, risk list and migration plan.

## 1B. Two-tenant test harness

Create test tenants: - `TEN` - `SECOND_TEST_COMPANY`

Create overlapping test cases for: - Users and duplicate email across
workspaces. - Sources, topics, articles and publications. - Jobs, job
events and model runs. - Secrets, integrations and destinations. -
Files, exports, cache and object paths. - Search, filters, settings and
audit records.

Test that tenant A cannot read, mutate, search, export, publish or
inspect tenant B's data.

Create deliberately malformed jobs where the job tenant differs from the
article, publication, social post or connector tenant. The worker must
fail closed before changing data or calling external systems.

**Acceptance:** Cross-tenant tests prove isolation for HTTP APIs and
worker paths. Do not claim tenant isolation is complete based on only a
few CRUD tests.

## 1C. Tenant identity, membership and authentication

Implement: - `TenantMembership` or equivalent user-to-tenant membership
model. - A user may belong to multiple tenants. - Explicit active
workspace context. - Workspace selector in the dashboard. - Invitation
flow with expiry and one-time token. - Tenant creation and onboarding
flow. - Tenant owner/admin/editor/reviewer/viewer roles. - Platform
operator role separate from tenant roles. - Session and API request
membership validation. - Unambiguous login for duplicate email
memberships. - Tenant suspension and user removal. - Secure
bootstrap/setup process that cannot race or create multiple first
owners.

Never trust `tenant_id` supplied by a browser or model as the authority.
Resolve tenant access from the authenticated principal and verified
membership.

## 1D. Database and tenant integrity

-   Add `tenant_id` to all tenant-owned records where appropriate.
-   Add tenant-consistent parent relationships.
-   Use composite foreign keys for tenant-owned parent/child relations
    where appropriate.
-   Evaluate PostgreSQL Row-Level Security as defence in depth.
-   Ensure connection/session tenant context is set safely and reset
    between requests/jobs.
-   Audit uniqueness constraints so they are intentionally global or
    tenant-scoped.
-   Add indexes based on actual query patterns.
-   Extend migration tests to verify indexes, unique constraints,
    foreign keys and RLS policies.
-   Test migrations from the existing TEN database without data loss.
-   Define a safe migration and rollback process.

Tenant scoping in application queries remains mandatory even if RLS is
enabled.

## 1E. Worker and job ownership

For every worker step: - Load the persisted job. - Resolve tenant from
the job record. - Validate each referenced entity belongs to that
tenant. - Validate the entity state permits the action. - Validate tool
and integration permission. - Use idempotency keys for external side
effects. - Record audit event before/after important actions. - Fail
closed on mismatch.

Do not accept tenant ownership from job payload fields if it conflicts
with the persisted job record.

## 1F. Integration and secret security

-   Remove implicit global environment credential fallbacks for
    customer-owned integrations.
-   Keep platform infrastructure secrets separate from tenant connector
    secrets.
-   Encrypt tenant credentials at rest.
-   Use a dedicated encryption key separate from application signing
    key.
-   Define key rotation and re-encryption process.
-   Mask secret values in APIs, logs and dashboard.
-   Add create, test, rotate, revoke and last-used metadata.
-   Scope credentials by connector and permitted actions.
-   Validate every outbound URL from fetchers, webhooks, CMS adapters
    and connectors.
-   Harden SSRF protection, DNS rebinding and redirect handling.
-   Configure trusted proxy IP handling.
-   Replace process-local rate limiting with shared rate limiting (for
    example Redis) for multi-instance deployment.
-   Apply network egress restrictions where practical.

## 1G. Queue fairness, quotas and usage baseline

Keep the existing durable queue and extend it: - Separate IO, browser,
model and integration lanes. - Per-tenant concurrency limits. -
Per-tenant queue quotas and job priorities. - Fair scheduling so one
tenant cannot starve another. - Retry with bounded exponential
backoff. - Dead-letter state and manual retry. - Job cancellation and
timeout. - Idempotency for repeated triggers. - Queue age and execution
duration metrics. - Track pages fetched, model tokens/time where
available, storage and jobs. - Define initial per-tenant resource
limits.

A named agent does not need an always-on process. Most agent tasks
should be queued executions sharing controlled worker pools.

## 1H. Deployment hardening

-   Keep Docker Compose initially unless measured needs justify
    orchestration.
-   Pin container image versions; avoid unpinned `latest` in production.
-   Separate API, scheduler, worker lanes and model service processes.
-   Tune Postgres connection pool and account for all API/worker
    replicas.
-   Add Redis health and persistence policy appropriate to queues.
-   Keep database backups off the same VPS.
-   Test restore, not just backup creation.
-   Add central logs, metrics, health checks and alerts.
-   Configure HTTPS, firewall, SSH keys, restricted admin access and
    secrets.
-   Do not expose Postgres, Redis, Ollama or internal worker ports
    publicly.
-   Add staging and production deployment environments.
-   Document rollback and incident response.

## 1I. Phase 1 folder structure additions

Use the current repository conventions; do not move working code merely
to match this proposed structure.

``` text
docs/
  audits/
    BASELINE_AUDIT.md
    TENANT_ISOLATION_TESTS.md
  architecture/
    TENANCY.md
    AUTH_AND_RBAC.md
    JOB_EXECUTION.md
  security/
    THREAT_MODEL.md
    SECRETS_AND_KEYS.md
    OUTBOUND_NETWORK_POLICY.md
  operations/
    BACKUP_RESTORE.md
    INCIDENT_RUNBOOK.md
    DEPLOYMENT.md

apps/
  api/
    app/
      core/
      models/
      routers/
      services/
      queue/
      worker/
    tests/
      tenancy/
      security/
      workers/
      migrations/
  web/
    app/
    components/
    lib/

infra/
  compose/
  proxy/
  monitoring/
  scripts/
```

## Phase 1 release gate

Phase 1 is complete only when: - TEN still passes its existing
regression suite. - A second tenant can be created in a controlled
environment. - A user can belong to more than one tenant and switch
workspaces safely. - Cross-tenant API, file, cache, search, job and
integration tests pass. - Worker ownership mismatch is rejected before
side effects. - Customer connector credentials cannot fall back to
another tenant's secret. - Outbound destinations have consistent
security validation. - Queue quotas and tenant fairness are tested. -
Backup restoration has been tested. - A staging deployment is repeatable
and documented.

**Phase 1 end product:** Secure multi-tenant LayerFlow foundation with
TEN still operational and one controlled second tenant supported.

------------------------------------------------------------------------

# PHASE 2 --- Universal agent, workflow and automation platform

**Outcome:** Companies can configure and operate different types of
agents and automations through their own workspace, using reusable
capabilities rather than customer-specific backend forks.

This is where LayerFlow becomes domain-agnostic.

## 2A. Agent registry

Create a central registry for reusable agent definitions.

Each agent definition should include: - Stable agent ID and name. -
Description and business outcome. - Version and lifecycle status. -
Input JSON schema. - Output JSON schema. - Prompt/instruction version. -
Model policy. - Allowed tools and permissions. - Timeout and retry
policy. - Token/context/cost limits. - Expected execution type: IO,
model, browser or integration. - Approval requirements. - Evaluation
cases and quality thresholds. - Owner and audit metadata.

Separate: - **Agent type/template:** reusable platform definition. -
**Tenant agent instance:** tenant-configured version with its own
settings. - **Agent run:** one execution with input, output, state, logs
and usage.

Do not allow a tenant to upload arbitrary Python code or shell scripts
as an agent. Begin with code-backed tools and validated configuration.

## 2B. Tool registry and permissions

Build a registry of narrow tools, such as: - Search approved sources. -
Fetch public URL under source policy. - Parse webpage/document. - Query
tenant knowledge base. - Read/write permitted tenant records. - Create
draft. - Send notification. - Create calendar event. - Create CRM
lead. - Send approved webhook. - Publish through an authorised
destination.

Each tool must define: - Input/output schema. - Permission scope. -
Tenant boundary. - Rate and concurrency limit. - Network/data access
policy. - Side-effect classification. - Approval requirement. - Audit
event. - Timeout and error policy.

Use explicit allowlists. A model must never be allowed to invent a tool
name, access arbitrary tenant data or execute unrestricted SQL/shell
commands.

## 2C. Generic workflow engine

Extend the current deterministic editorial orchestrator into a reusable
versioned workflow runtime.

Required features: - Workflow definition and version. - Trigger
definitions. - Typed workflow inputs and outputs. - Step graph and
dependency validation. - Agent/tool/deterministic-code step types. -
Conditions and branching. - Retry and timeout. - Human approval and
rejection. - Pause, resume and cancel. - Idempotency. - Run history and
step-level logs. - Version pinning so active runs continue on their
original workflow version. - Event emission for dashboards and webhooks.

Start with a constrained DAG/state-machine model. Do not start with a
fully free-form autonomous planner.

## 2D. Automation and trigger engine

An automation is a workflow plus a trigger and execution policy.

Support: 1. Manual run from dashboard/API. 2. Time-based schedule: once,
hourly, daily, weekly, monthly, custom cron with timezone. 3.
Event/webhook trigger. 4. Record-created or record-updated trigger. 5.
Upstream workflow completion trigger. 6. Conditional trigger based on a
monitored value or status. 7. Polling trigger for systems without
webhooks.

Every automation must define: - Tenant and owner. - Workflow ID and
pinned version. - Trigger type and timezone. - Inputs and scope. -
Enabled/paused state. - Max runs per period. - Concurrency policy. -
Duplicate suppression/idempotency. - Failure notification. - Retry
policy. - Approval requirements. - Resource budget. - Last run, next run
and run history.

For example, a teaching institute can configure: - Every weekday at 9
AM, collect new enquiries. - Qualify each lead using a configured
rubric. - Create or update CRM records. - Notify the assigned
counsellor. - Send a follow-up only through a connected, approved
messaging integration. - Escalate missing replies after a configured
interval. - Generate a daily enquiry report.

The institute chooses its schedule, messages, data fields, CRM, approval
and follow-up rules. These are tenant configuration and workflow-pack
settings, not hardcoded LayerFlow behaviour.

## 2E. Workflow builder UI

Build a usable visual builder after the backend schema/runtime is
stable.

Initial builder: - Select trigger. - Select workflow template. -
Add/remove/reorder steps. - Connect step outputs to next step inputs. -
Configure agent and tool settings. - Set conditions and approval
gates. - Configure schedules and timezone. - Validate workflow before
saving. - Run a test with sample data. - Preview expected side
effects. - Publish a version. - Pause/resume automation.

Do not let the visual editor save invalid or unpermissioned workflow
graphs. Backend validation is authoritative.

## 2F. Workflow packs

A workflow pack is an installable, versioned solution bundle.
Examples: - Editorial and news publishing. - College and education
information. - SEO audit and optimisation. - Teaching institute enquiry
operations. - Research and monitoring. - Customer support. - CRM and
lead management. - Document processing. - E-commerce operations. -
Custom company workflows.

A pack should contain: - Pack manifest and version. - Business outcome
and supported use cases. - Required agents and tools. - Workflow
templates. - Input/output schemas. - Data models or extension schema. -
Dashboard pages/widgets. - Required integrations. - Default schedules
and policies (disabled until configured). - Approval and safety rules. -
Evaluation dataset and acceptance criteria. - Installation and upgrade
migrations.

A pack is not a separate backend. It is a reusable module
installed/enabled for a tenant.

## 2G. Tenant-specific dashboard and navigation

Create one dashboard application whose navigation is generated from
tenant-enabled packs and permissions.

Common workspace areas: - Overview. - Agents. - Workflows. -
Automations/schedules. - Runs and activity. - Approvals. - Knowledge and
files. - Sources/data. - Integrations. - Team and roles. - Usage and
limits. - Settings and audit.

Pack-specific pages can add: - College catalogue and source review. -
Editorial studio and publishing calendar. - Teaching institute leads and
follow-ups. - SEO audit and page inventory. - Customer support inbox.

The dashboard may be branded per tenant, but do not fork the frontend
for every company. Existing client Next.js products can also use the
LayerFlow REST API/SDK.

## 2H. Model gateway and AI policy

Build a model gateway over existing provider interfaces.

Support: - Ollama/local model provider. - OpenAI-compatible provider. -
Additional provider adapters as required. - Per-tenant allowed
provider/model policy. - Encrypted credential references. - Model
fallback rules. - Task-based model routing. - Context/token limits. -
Cost budgets. - Concurrency slots. - Timeout and circuit breaker. -
Provider health and latency. - Model output schema validation. -
Prompt/model version logging. - Evaluation and regression testing.

Possible routing policy: - Classification and extraction → small/cheap
model. - Long-form writing and synthesis → stronger model. - Embeddings
→ embedding model. - High-risk facts or external side effects →
deterministic validation and human approval.

Never promise model quality solely from model size. Benchmark
representative tasks and measure accuracy, latency, cost and failure
rate.

## 2I. Knowledge and RAG

Add tenant-scoped knowledge management: - Upload documents and approved
URLs. - Parse and chunk files. - Store metadata and source provenance. -
Generate embeddings through a configured provider. - Store vectors in
pgvector or another selected vector store. - Enforce tenant and document
permissions at retrieval time. - Support document deletion and
re-indexing. - Show citations/source references in outputs. - Track
document version and ingestion status. - Prevent one tenant's embeddings
or files from appearing in another tenant's results.

RAG is a capability used by workflows, not a separate product
requirement for every agent.

## 2J. Reusable browser, scraping and data pipeline

Build a governed data acquisition pipeline: 1. Source registry and
permission/terms notes. 2. Allowed domain/path policies. 3. Scheduler
and per-domain rate limits. 4. HTTP fetch or approved browser worker. 5.
Parse and extract. 6. Normalise into versioned schemas. 7. Deduplicate
and entity-match. 8. Validate and score confidence. 9. Preserve source
URL, observed time and evidence. 10. Detect changes and stale data. 11.
Route conflicts for human review. 12. Deliver through tenant API, export
or approved connector.

Prefer official APIs, public datasets, RSS and sitemaps where available.
Respect robots directives, website terms, copyright, privacy and rate
limits. Do not bypass authentication, paywalls, CAPTCHAs or technical
access controls.

## 2K. Integrations, REST API, SDK, webhooks and MCP

REST API and webhooks are the primary integration contract.

Build: - Versioned API routes. - Tenant-scoped API keys/service
accounts. - Scopes, rotation, revocation and last-used metadata. -
Signed inbound/outbound webhooks. - Retry and delivery history. -
Idempotency. - Typed TypeScript SDK for Next.js clients. - OpenAPI
documentation. - Integration test harness.

MCP is an optional adapter exposing selected authorised platform
operations as tools. MCP must call the same backend services and enforce
the same tenant checks, quotas and audit events. Do not make MCP
mandatory for Next.js integration.

## 2L. Agent evaluation and quality controls

Every production workflow pack should have: - Representative test
inputs. - Expected schema and quality rules. - Grounding/source
requirements. - Regression tests. - Human acceptance feedback. - Failure
taxonomy. - Accuracy/coverage/freshness measures where applicable. -
Latency and cost thresholds. - Version comparison before rollout.

Use deterministic checks wherever possible. For research/news/education
facts, store evidence and distinguish observed facts from
model-generated summaries.

## Phase 2 release gate

Phase 2 is complete only when: - A tenant can enable a workflow pack
without a code fork. - A tenant admin can configure an agent instance
safely. - Tools are permissioned and tenant-scoped. - A workflow can run
asynchronously with status, retries and audit. - An automation can be
scheduled with timezone, limits and pause/resume. - A workflow can
require human approval before external side effects. - A second distinct
workflow pack works using shared runtime/capabilities. - A Next.js
customer app can trigger and inspect a run through the documented API. -
Model provider configuration and usage are tenant-aware. - Evaluation
tests demonstrate the agreed workflow quality.

**Phase 2 end product:** A reusable agent and automation platform where
different companies can configure their own agents, tools, workflows,
schedules and dashboards.

------------------------------------------------------------------------

# PHASE 3 --- Commercial product, operations, scale and ecosystem

**Outcome:** LayerFlow becomes a production-ready platform that can
onboard more companies, operate reliably, control costs and support
different customer sizes.

## 3A. Customer onboarding and self-service

Build a guided onboarding flow: 1. Create company workspace. 2. Add
company profile and branding. 3. Invite team members. 4. Select workflow
packs. 5. Configure data/source requirements. 6. Connect integrations.
7. Select model policy. 8. Set approval rules. 9. Configure first
automation. 10. Test with sample input. 11. Review permissions and
estimated resource use. 12. Activate the workflow.

A customer should be able to configure standard packs without a
developer. Custom integration or bespoke workflow work can remain a paid
implementation service.

## 3B. Commercial plans and metering

Introduce pricing only after metering is reliable.

Measure per tenant: - Active users. - Workflow runs. - Agent step
executions. - Pages fetched/browser minutes. - Model tokens, inference
time or provider cost where available. - Storage and vector usage. -
Integration events. - API requests. - Retention and export volume.

Plan limits: - Monthly usage allowance. - Max concurrent workflows. -
Max browser sessions. - Max scheduled automations. - Model/provider
access. - Storage limit. - Team seats. - Support level. - Optional
dedicated infrastructure.

Provide warnings, usage breakdown, hard/soft limits and overage policy.
Never silently allow one tenant to create unlimited costs.

## 3C. Platform operator dashboard

Build a separate operator console: - Tenant list and status. - Plan and
usage. - Enabled packs and workflow versions. - Queue health and oldest
job. - Worker health and concurrency. - Model/provider health. - Cost
and usage trends. - Integration delivery failures. - Security events and
audit access. - Backup status. - Tenant support access with reason and
audit trail. - Suspension and incident controls.

Operator access must be restricted and audited. Support staff should not
casually browse customer content.

## 3D. Reliability and observability

Add: - Structured logs with tenant ID, run ID and step ID. - Trace IDs
across API, queue, worker, model and connector calls. - Metrics for
queue age, throughput, error rates and retries. - Per-tenant latency and
usage dashboards. - Alerts for stuck jobs, queue backlog, worker crash,
disk pressure, DB pool saturation and model failures. - Dead-letter
inspection and controlled replay. - Runbook for provider outage, DB
failure and credential compromise. - Backup restore drills. - Deployment
rollback. - Status page or customer incident communication process.

## 3E. Scaling architecture

Start with a modular monolith and separate worker processes. Split
services only when there is a measured reason.

Scale dimensions independently: - API replicas for HTTP traffic. - IO
workers for scraping and connector tasks. - Browser workers for
Playwright-heavy jobs. - Model workers/GPU hosts for inference. -
Database capacity for query and connection load. - Object storage for
files and artifacts.

Consider managed Postgres/Redis as operational requirements grow. Add
read replicas, connection poolers or partitioning only after metrics
justify them.

Kubernetes is not a day-one requirement. Docker Compose can serve an
early production deployment if backups, updates, resource limits and
monitoring are managed properly.

## 3F. Customer isolation tiers

Offer clear deployment tiers: - **Shared SaaS:** shared
platform/database cluster with strict tenant scoping and verified
isolation. - **Dedicated data boundary:** dedicated database or separate
data services for customers with stronger contractual requirements. -
**Dedicated deployment:** separate application/worker/model
infrastructure for high-load or enterprise requirements.

Do not market logical tenant separation as a dedicated infrastructure
boundary.

## 3G. Data lifecycle and compliance operations

Implement: - Tenant data export. - Tenant deletion/suspension
workflow. - Retention configuration. - Audit log retention. - File and
embedding deletion. - Credential revocation. - Backup and restore
policy. - Data processing and subprocessor documentation as required by
customer contracts. - Regional hosting/data residency decisions where
required. - Security review and penetration testing before larger
enterprise commitments.

## 3H. Agent/workflow ecosystem

After the core platform is stable: - Internal workflow pack catalogue. -
Pack versioning and upgrade path. - Private tenant-specific packs. -
Reusable connector catalogue. - Templates and starter automations. -
Optional partner/developer SDK. - Pack certification and security
review. - Usage analytics to identify popular workflows.

Do not allow untrusted public agent code to run directly in the core
worker environment. Any third-party executable extension needs
sandboxing, isolation, permission review and resource controls.

## Phase 3 release gate

Phase 3 is complete when: - A new customer can onboard and configure a
standard workflow pack without code changes. - Usage, cost and quotas
are visible and enforceable. - Operator dashboard supports safe
multi-tenant operations. - Backups, restore, monitoring and incident
procedures are tested. - Worker and model capacity can scale
independently. - Customer export, deletion and credential revocation
work. - API/SDK/webhooks are documented and versioned. - Performance
targets are backed by representative load tests. - Security review is
completed for the intended customer tier.

**Phase 3 end product:** Commercial LayerFlow platform with self-service
tenant workspaces, reusable agent/automation packs, metering,
operational controls and independently scalable infrastructure.

------------------------------------------------------------------------

# 4. Target repository structure

The current repository should be evolved incrementally. This is the
intended logical structure, not an instruction to move every existing
file immediately. Preserve working module paths until a deliberate
refactor is approved.

``` text
layerflow/
│
├── apps/
│   ├── api/                         # FastAPI control plane and APIs
│   │   ├── app/
│   │   │   ├── core/                # Config, security, dependencies
│   │   │   ├── tenancy/             # Tenant context and membership
│   │   │   ├── auth/                # Sessions, invites, service accounts
│   │   │   ├── models/              # ORM models
│   │   │   ├── schemas/             # API request/response schemas
│   │   │   ├── routers/             # Versioned API routes
│   │   │   ├── services/            # Business services
│   │   │   ├── agents/              # Agent definitions/runtime adapters
│   │   │   ├── tools/               # Tool registry and implementations
│   │   │   ├── workflows/           # Workflow definitions/runtime
│   │   │   ├── automations/         # Triggers and scheduler
│   │   │   ├── queue/               # Durable queue and dispatch
│   │   │   ├── providers/           # LLM/embedding providers
│   │   │   ├── integrations/        # CRM/CMS/email/calendar/etc.
│   │   │   ├── knowledge/           # Document ingestion and retrieval
│   │   │   ├── observability/       # Logs, metrics, traces
│   │   │   └── adapters/            # External publishing/connectors
│   │   ├── migrations/
│   │   └── tests/
│   │       ├── unit/
│   │       ├── integration/
│   │       ├── tenancy/
│   │       ├── security/
│   │       ├── workflows/
│   │       ├── workers/
│   │       └── performance/
│   │
│   ├── web/                         # LayerFlow workspace/dashboard
│   │   ├── app/
│   │   │   ├── (public)/
│   │   │   ├── (auth)/
│   │   │   ├── (workspace)/
│   │   │   └── (operator)/
│   │   ├── components/
│   │   │   ├── shell/
│   │   │   ├── agents/
│   │   │   ├── workflows/
│   │   │   ├── automations/
│   │   │   ├── approvals/
│   │   │   ├── integrations/
│   │   │   └── usage/
│   │   ├── lib/
│   │   └── tests/
│   │
│   └── operator/                    # Optional separate operator app
│
├── workers/
│   ├── io/                          # HTTP fetch, parsing, sync
│   ├── browser/                     # Playwright isolated workers
│   ├── model/                       # LLM and embedding jobs
│   └── integrations/                # External side-effect workers
│
├── packages/
│   ├── contracts/                   # Shared JSON schemas/OpenAPI types
│   ├── python-sdk/
│   ├── typescript-sdk/
│   ├── workflow-contracts/
│   └── integration-contracts/
│
├── packs/
│   ├── editorial/
│   ├── education-catalog/
│   ├── teaching-institute/
│   ├── seo-operations/
│   ├── research-monitoring/
│   └── examples/
│
├── infra/
│   ├── docker/
│   ├── compose/
│   ├── proxy/
│   ├── database/
│   ├── redis/
│   ├── monitoring/
│   ├── backup/
│   └── scripts/
│
├── docs/
│   ├── product/
│   │   ├── BUILD.md
│   │   ├── MULTI_PRODUCT.md
│   │   ├── PRODUCT_VISION.md
│   │   └── WORKFLOW_PACKS.md
│   ├── audits/
│   │   ├── CURRENT_STATE_AUDIT.md
│   │   └── BASELINE_AUDIT.md
│   ├── architecture/
│   │   ├── SYSTEM_ARCHITECTURE.md
│   │   ├── TENANCY.md
│   │   ├── AGENT_RUNTIME.md
│   │   ├── WORKFLOW_ENGINE.md
│   │   ├── AUTOMATION_ENGINE.md
│   │   ├── MODEL_ROUTER.md
│   │   └── INTEGRATIONS.md
│   ├── security/
│   │   ├── THREAT_MODEL.md
│   │   ├── TENANT_ISOLATION.md
│   │   ├── SECRETS.md
│   │   └── OUTBOUND_NETWORK_POLICY.md
│   ├── operations/
│   │   ├── DEPLOYMENT.md
│   │   ├── BACKUP_RESTORE.md
│   │   ├── MONITORING.md
│   │   └── INCIDENT_RUNBOOK.md
│   └── roadmap/
│       ├── PHASE_1.md
│       ├── PHASE_2.md
│       └── PHASE_3.md
│
├── scripts/
├── tests/
├── .env.example
├── docker-compose.yml
├── README.md
└── pyproject.toml
```

## 4.1 Folder structure rules

-   Keep domain logic out of API route handlers.
-   Keep model provider implementations behind provider interfaces.
-   Keep tool implementations separate from agent prompts.
-   Keep workflow definitions versioned and validated.
-   Keep tenant context explicit in service and worker boundaries.
-   Keep external side effects in controlled integration adapters.
-   Keep workflow pack configuration separate from platform core.
-   Avoid circular imports between agents, tools, workflows and
    integrations.
-   Do not make every folder a separate microservice.
-   Do not duplicate the same capability for each customer.
-   Add tests beside the relevant domain boundary.
-   Use a clear deprecation policy for old APIs and workflow versions.

------------------------------------------------------------------------

# 5. Core data model (logical target)

This is a logical model. Map it to the existing SQLAlchemy schema and
migrations rather than blindly creating duplicate tables.

## 5.1 Identity and tenancy

-   `Tenant`
-   `User`
-   `TenantMembership`
-   `Invitation`
-   `Session`
-   `Role`
-   `Permission`
-   `ServiceAccount`
-   `ApiKey`

## 5.2 Agent and tool definitions

-   `AgentDefinition`
-   `AgentVersion`
-   `TenantAgent`
-   `AgentRun`
-   `AgentRunEvent`
-   `ToolDefinition`
-   `ToolVersion`
-   `TenantToolPermission`

## 5.3 Workflows and automations

-   `WorkflowDefinition`
-   `WorkflowVersion`
-   `TenantWorkflow`
-   `WorkflowRun`
-   `WorkflowStepRun`
-   `Automation`
-   `AutomationTrigger`
-   `Schedule`
-   `ApprovalRequest`

## 5.4 Packs and schemas

-   `WorkflowPack`
-   `WorkflowPackVersion`
-   `TenantPackInstallation`
-   `PackConfiguration`
-   `DataSchemaDefinition`
-   `SchemaVersion`

## 5.5 Knowledge and sources

-   `Source`
-   `SourcePolicy`
-   `Document`
-   `DocumentVersion`
-   `DocumentChunk`
-   `Evidence`
-   `ExtractedRecord`
-   `RecordFieldEvidence`
-   `DataChange`
-   `ReviewDecision`

## 5.6 Integrations and usage

-   `Integration`
-   `IntegrationCredential`
-   `WebhookEndpoint`
-   `WebhookDelivery`
-   `ModelProviderConfig`
-   `UsageRecord`
-   `Quota`
-   `AuditLog`
-   `Notification`

All tenant-owned rows need an explicit tenant ownership strategy. Do not
create every logical table if an equivalent safe table already exists.

------------------------------------------------------------------------

# 6. API contract direction

Use versioned REST APIs as the dependable integration surface.

Example endpoint groups:

``` text
/api/v1/auth/*
/api/v1/tenants/*
/api/v1/workspaces/*
/api/v1/memberships/*
/api/v1/agents/*
/api/v1/tools/*
/api/v1/workflow-packs/*
/api/v1/workflows/*
/api/v1/automations/*
/api/v1/runs/*
/api/v1/approvals/*
/api/v1/knowledge/*
/api/v1/sources/*
/api/v1/integrations/*
/api/v1/webhooks/*
/api/v1/usage/*
/api/v1/operator/*
```

Example operations:

``` http
POST /api/v1/agents/{agent_id}/runs
GET  /api/v1/runs/{run_id}
GET  /api/v1/runs/{run_id}/events
POST /api/v1/runs/{run_id}/cancel
POST /api/v1/approvals/{approval_id}/approve
POST /api/v1/automations
POST /api/v1/automations/{automation_id}/pause
POST /api/v1/automations/{automation_id}/resume
GET  /api/v1/usage
```

The authenticated membership determines tenant scope. A client-supplied
tenant ID must never override the verified active tenant.

For Next.js clients: - Provide a typed TypeScript SDK. - Support secure
server-side API calls. - Support webhook signature verification. -
Provide run status polling or SSE. - Document rate limits, idempotency
and error responses.

MCP can expose selected operations, but it must reuse the same auth,
permissions, quota and audit services.

------------------------------------------------------------------------

# 7. Example: tomorrow a teaching institute becomes a customer

This example demonstrates why the platform must be configurable. It is
not a requirement to hardcode a teaching institute product into the
core.

## Customer requirements discussion

The institute may request: - Collect enquiries from a website form. -
Add leads from approved channels. - Detect duplicate enquiries. -
Categorise course interest. - Assign counsellors. - Send follow-up
reminders. - Schedule demo classes. - Notify students about class
changes. - Send attendance or fee reminders. - Prepare daily enquiry and
conversion reports.

## Configuration-based solution

1.  Create the institute tenant.
2.  Enable a teaching-institute workflow pack or configure a private
    workflow.
3.  Connect its existing website form/API or approved CRM.
4.  Define its own lead fields and course catalogue.
5.  Connect approved email/SMS/WhatsApp/calendar providers as available
    and authorised.
6.  Set working days, timezone and business hours.
7.  Configure lead assignment and follow-up rules.
8.  Configure message templates and approval requirements.
9.  Set schedules and concurrency limits.
10. Run sample leads in test mode.
11. Have the institute approve templates and side effects.
12. Activate the automation.

## Example workflow

``` text
New enquiry received
       |
       v
Validate required fields
       |
       v
Check duplicate lead
       |
       v
Classify course interest
       |
       v
Assign counsellor
       |
       v
Create/update CRM record
       |
       v
Approval or approved message policy
       |
       v
Send follow-up through connected provider
       |
       v
Schedule reminder if no response
       |
       v
Daily performance report
```

The institute configures its own: - Business hours and holidays. -
Follow-up timing. - Course categories. - Lead qualification criteria. -
Counsellor assignment. - Message templates and language. - Connected CRM
and messaging provider. - Approval rules. - Report schedule.

LayerFlow supplies the shared workflow runtime, agents, tools,
scheduler, logs and integrations.

**Do not promise a connector before confirming the customer has an
authorised account/API and the provider's current API permits the
intended action.** For WhatsApp, SMS, email and other messaging, use
official/approved integrations and consent-aware rules. Avoid
unsolicited or non-compliant messaging.

------------------------------------------------------------------------

# 8. VPS and infrastructure planning

The audit states that current Compose configuration is a single-stack
baseline and has not been load-tested for multiple customers. The
proposed KVM 8 has 8 vCPU, 32 GB RAM and 400 GB NVMe according to the
customer's screenshot. This is a reasonable candidate for the initial
application stack, not a proven capacity guarantee.

## 8.1 Initial deployment

On the KVM 8, initially run: - Caddy/Nginx reverse proxy. - Next.js
dashboard. - FastAPI API. - PostgreSQL if using a single-host starting
deployment. - Redis. - Scheduler. - Small controlled IO worker pool. -
Monitoring and backup agent.

Keep model inference off this VPS if it competes with
application/database memory. Do not assume the plan has a GPU.

## 8.2 Separate capacity lanes

As usage grows, separate: - Browser/Playwright workers. - Scraping/IO
workers. - Model inference workers. - Database. - API/control plane.

A separate GPU server is needed for useful self-hosted model throughput.
Select GPU VRAM based on the exact model, quantisation, context length
and concurrency benchmark. A CPU-only server can run some small
quantised models slowly, but is not a substitute for GPU inference.

## 8.3 Capacity is based on workload, not agent count

Record per tenant: - Active users and API requests. - Workflow runs per
hour/day. - Concurrent workflow steps. - Browser sessions and pages
fetched. - Average page size and extraction time. - Model requests,
input/output tokens and generation time. - Queue age and retry rate. -
Database query latency and connections. - Storage growth and retention.

Start with conservative concurrency and raise limits only after
mixed-tenant load tests.

## 8.4 Scaling path

1.  One KVM 8 app/database deployment for a controlled early production
    pilot.
2.  Add a separate worker VPS when browser/IO jobs impact API latency.
3.  Add separate GPU inference when model queue delay or quality
    requirements justify it.
4.  Move PostgreSQL to managed/dedicated database when uptime, I/O or
    connection needs justify it.
5.  Add more worker replicas and model capacity independently.
6.  Offer dedicated tenant infrastructure for enterprise contracts or
    unusual workload.

Do not buy several large servers before representative benchmarks. Do
not promise 150 concurrent users or 35 simultaneous agent executions
without testing the actual workload.

------------------------------------------------------------------------

# 9. Engineering standards and non-negotiable rules

## Security

-   Tenant isolation enforced at API, service, worker, database and file
    boundaries.
-   Least-privilege permissions.
-   Secrets encrypted and never logged.
-   Outbound URL/SSRF protection on every connector.
-   No arbitrary model-generated shell, SQL or Python execution.
-   Audit all external side effects.
-   Rate and resource limits per tenant.

## Reliability

-   Durable queue.
-   Idempotent operations.
-   Retries with backoff.
-   Dead-letter handling.
-   Cancellation and timeouts.
-   Health checks and monitoring.
-   Off-site backups and tested restore.
-   Versioned workflows and rollback.

## Product quality

-   Structured outputs and schema validation.
-   Source provenance for factual research.
-   Confidence and stale-data states where applicable.
-   Human approval for risky actions.
-   Evaluation cases for each pack.
-   Clear error and recovery UI.

## Maintainability

-   Modular monolith first.
-   Explicit service boundaries.
-   Typed schemas and contracts.
-   Versioned migrations.
-   API compatibility policy.
-   Reusable SDK and integrations.
-   No customer-specific backend forks without a documented reason.
-   No unnecessary microservices/Kubernetes at the start.

------------------------------------------------------------------------

# 10. Required documentation set

Maintain these documents as implementation progresses:

``` text
docs/
  product/
    BUILD.md                         # This master specification
    PRODUCT_VISION.md
    MULTI_PRODUCT.md
    WORKFLOW_PACKS.md
    CUSTOMER_ONBOARDING.md

  audits/
    CURRENT_STATE_AUDIT.md
    BASELINE_AUDIT.md
    SECURITY_REVIEW.md

  architecture/
    SYSTEM_ARCHITECTURE.md
    TENANCY.md
    AUTH_AND_RBAC.md
    AGENT_RUNTIME.md
    TOOL_REGISTRY.md
    WORKFLOW_ENGINE.md
    AUTOMATION_ENGINE.md
    MODEL_ROUTER.md
    KNOWLEDGE_RAG.md
    INTEGRATIONS.md
    API_CONTRACTS.md

  security/
    THREAT_MODEL.md
    TENANT_ISOLATION.md
    SECRETS_MANAGEMENT.md
    OUTBOUND_NETWORK_POLICY.md
    DATA_RETENTION.md

  operations/
    DEPLOYMENT.md
    VPS_SIZING.md
    BACKUP_RESTORE.md
    MONITORING.md
    INCIDENT_RUNBOOK.md
    RELEASE_ROLLBACK.md

  roadmap/
    PHASE_1.md
    PHASE_2.md
    PHASE_3.md
    RELEASE_GATES.md
```

Do not create empty documents in bulk. Create/update each as its design
is approved and implemented. Keep the current-state audit factual and do
not edit it to claim future work is already complete.

------------------------------------------------------------------------

# 11. Definition of the final product

LayerFlow is ready for its intended multi-company product direction
when:

1.  Multiple companies can have separate workspaces and users.
2.  A user can belong to multiple companies and switch safely.
3.  Cross-tenant access is blocked and covered by automated tests.
4.  A company can enable a workflow pack without a backend fork.
5.  Companies can configure agents, tools, schedules, triggers and
    approval rules.
6.  Workflows execute asynchronously with reliable state, retries and
    logs.
7.  Different Next.js products can integrate through documented
    APIs/SDK/webhooks.
8.  MCP is available as an optional authorised interface.
9.  Local and hosted models can be routed through a controlled gateway.
10. Knowledge/RAG and source evidence are tenant-isolated.
11. Scraping/data pipelines have source policies, rate limits,
    provenance and review.
12. Usage and resource limits prevent one customer overwhelming others.
13. Platform operators can monitor and support customers safely.
14. Data export, deletion, credential revocation and backup recovery are
    available.
15. Performance claims are supported by representative load tests.

------------------------------------------------------------------------

# 12. First actions --- start here

Do these in order:

1.  Save this document as `docs/product/BUILD.md`.
2.  Keep the existing `multipleproduct.md` and `CURRENT_STATE_AUDIT.md`
    as source/reference documents.
3.  Ask the coding agent to verify the current repository against the
    audit before making changes.
4.  Create a branch for Phase 1.
5.  Run the current test suite and save the baseline.
6.  Implement the two-tenant test harness.
7.  Fix isolation and worker ownership problems.
8.  Implement memberships/workspace switching.
9.  Remove shared customer connector secret fallbacks and harden
    outbound requests.
10. Add tenant queue fairness, quotas and operational metrics.
11. Pass the Phase 1 release gate before starting Phase 2.

## Final instruction to the engineering agent

Treat this document as the master target specification, not permission
to implement every phase in one uncontrolled change.

Work one phase and one milestone at a time. Before each milestone: -
Inspect the existing implementation. - Identify files to reuse and files
to change. - Propose schema/API changes. - Identify migration and
rollback risk. - Define tests and acceptance criteria.

After each milestone: - Run relevant unit, integration, migration and
security tests. - Report exact files changed. - Report test results and
known gaps. - Update documentation to reflect actual implementation. -
Stop at the release gate and wait for review.

Never claim a feature is implemented because a plan, prompt, UI mockup
or schema proposal exists. Only verified code, tests and deployed
behaviour count.
