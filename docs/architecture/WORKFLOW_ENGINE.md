# Workflow engine: current implementation

## Runtime

Workflow definitions have immutable, numbered `WorkflowVersion` rows. A tenant enables a version through `TenantWorkflow`; a `WorkflowRun` captures that version ID and validated input at creation. The API enqueues `workflow_run`, and the worker invokes `run_workflow`. The constrained graph supports `tool`, `agent`, `condition`, `approval`, and `end` steps. Step inputs can reference the initial input or prior outputs. Each step has a persisted `WorkflowStepRun`; runs and step details are tenant-filtered when read.

Approval-required steps pause with an `ApprovalRequest`. An authorized reviewer can approve and enqueue a continuation or reject the run. The continuation replays completed steps from stored outputs and continues at the approved step. Run creation accepts idempotency keys and reports conflicts if a key is reused with different input or a different workflow. Queue retries reuse the pinned workflow and completed step outputs; per-tool timeouts and administrator cancellation are supported. Cancellation is checked between steps and does not interrupt a provider call already in progress.

## Catalog and capabilities

`app/packs/catalog.py` supplies two code-backed examples: `education-catalog` and `editorial-operations`. `app/tools/registry.py` is the execution allowlist; user-authored workflow JSON cannot name unregistered tools or execute arbitrary Python, SQL, or shell. `agent.json_transform` is the current code-backed agent implementation. Tool scope checks are enforced when each step executes.

## Automation

Workflow runs and knowledge ingestion use the worker's model lane because they can invoke model and embedding providers; the current model concurrency setting therefore bounds them. The scheduler dispatches enabled interval, daily and weekly automations from worker housekeeping. Calendar schedules use IANA timezones, skip nonexistent local times at DST gaps, and apply a rolling 24-hour run cap, per-automation concurrency cap, tenant-active check and idempotency prefix. Automations are created paused and must be resumed explicitly. Signed inbound webhooks can start a version-pinned workflow; record-change and polling triggers are not implemented.

## API and UI

The FastAPI workflow router exposes pack install, agent enable/disable, workflow create/version publish, run start/read/cancel, approval decisions, and interval/calendar/webhook automation create/list/pause/resume. Signed inbound webhook triggers create version-pinned workflow runs. Outbound completion/failure/approval events use durable webhook delivery jobs. The Next.js dashboard has agents, workflows, runs/approvals, automations and webhook pages. `packages/typescript-sdk` supplies a server-side REST client. API keys are scoped and hashed at rest; the raw value is returned once on creation/rotation.

## Known limits

- Run cancellation is cooperative between steps; it does not interrupt an in-flight provider call. Resume after process death in the middle of an uncommitted side effect is not safe without idempotent connector semantics.
- Only one agent handler and four narrow data/knowledge tools exist; no browser, scraper, CRM, publisher or generic integration tools are in this registry.
- Automation supports interval, daily/weekly weekday and signed inbound webhook triggers; it does not support custom cron, record-change or polling triggers.
- Pack manifests do not yet include upgrade migrations, extension data schemas, dashboard widgets or evaluation datasets.
- The builder is JSON-based rather than visual; graph validation is server-authoritative.
- Outbound webhooks are limited to workflow completion/failure/approval events; there is no MCP adapter, webhook replay UI or retention policy.
- Provider selection remains process-level. Tenant provider credentials/policy, dollar cost budgets and model concurrency quotas are not complete.

## Relevant code

- `apps/api/app/models/platform.py`
- `apps/api/app/services/workflows.py`
- `apps/api/app/routers/workflows.py`
- `apps/api/app/worker.py`
- `apps/api/app/tools/registry.py`
- `apps/api/app/agents/runtime.py`
- `apps/api/app/packs/catalog.py`
- `apps/api/app/routers/api_keys.py`
- `packages/typescript-sdk/src/index.ts`
