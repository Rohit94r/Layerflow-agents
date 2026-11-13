# Job execution and tenant fairness

Routers enqueue fixed job types in `apps/api/app/queue/jobs.py`. PostgreSQL claims use `FOR UPDATE SKIP LOCKED`; SQLite tests use the conditional status update. Queue admission reads `Tenant.settings.limits.active_jobs` (default 1,000). Claim ordering currently favors tenants with fewer running jobs, then lower numeric priority and older availability. It is best-effort and is not a strict concurrency-slot allocator.

`apps/api/app/worker.py` runs separate model and IO lanes. Before dispatch, it reloads the persisted job, requires an active tenant and verifies article/publication/social/source ownership. Only after validation does it build `AgentContext` and invoke the fixed handler registry. Handler types remain product/editorial-specific; this queue does not yet represent arbitrary customer workflows.

Job retries use bounded backoff and terminal failure state. Cancellation, execution deadlines, tenant-specific lane limits, exact execution duration/page/storage metering and a complete malformed-job test matrix remain open. The durable queue is PostgreSQL-backed, so Redis is not required for queue persistence; shared rate-limit windows also use PostgreSQL in this phase.
