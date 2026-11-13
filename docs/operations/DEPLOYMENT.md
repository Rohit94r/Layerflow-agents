# Deployment and staging checklist

The current `docker-compose.yml` is a one-VPS baseline. Before staging or production release:

- Pin Postgres, Ollama, Caddy and app images to reviewed versions/digests. Avoid `latest`.
- Keep database, Ollama, worker control and internal ports private; terminate HTTPS at the reverse proxy.
- Configure trusted proxy CIDRs exactly; leave unset for direct clients.
- Set API pool size and overflow from expected replica count and database connection limit. Budget separate worker/migration connections.
- Set the tenant's active job cap, model concurrency and IO concurrency from representative workload measurements.
- Configure firewall/egress policy and off-host backups; run a restore drill.
- Separate staging and production DBs, volumes, credentials, hostnames and provider keys. Never use production data in test fixtures.
- Deploy schema first only after verified backup. Deploy API/worker/web as a compatible set. Run TEN regression and second-tenant smoke checks.
- Record image IDs, Alembic revision, backup ID, operator and rollback decision.

Benchmark representative discovery, fetch, long-context model generation, publish and concurrent tenants. Record throughput, p50/p95 queue wait, run time, tokens, memory/VRAM, disk, DB connection usage and error rates. The repository has no evidence to provide a reliable VPS size for five or six projects until this benchmark exists.

Compose currently uses floating tags (`postgres:16-alpine`, `ollama/ollama:latest`, `caddy:2-alpine`, app `:latest`). No staging or deployment execution was possible in this environment because Docker is absent.
