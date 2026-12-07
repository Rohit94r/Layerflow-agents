# ADR-004: Neon (serverless Postgres) as the only system database

- **Status:** Accepted · **Date:** 2026-12-01

## Context

The platform needs one durable store for workspaces, agents and versions, runs and events, content, datasets, memory
and skills, and the job queue. It must work from a developer's PC and from the VPS, survive server loss and be
restorable to a point in time, all without operating a database server.

## Decision

- Neon holds everything, and both the local setup and the VPS use the same connection strings.
- The app accepts the connection string as copied from Neon. It converts it for asyncpg, enables SSL and disables
  prepared-statement caches on pooled (`-pooler`) hosts. Migrations prefer the direct string (`DATABASE_URL_DIRECT`).
- The job queue stays a Postgres table (no Redis): one fewer service, and jobs survive restarts.
- Neon point-in-time restore is the primary backup. `scripts/vps/backup.sh` adds a daily `pg_dump` copy and
  `scripts/vps/restore-check.sh` proves it restores.
- A local Postgres (compose profile `local-db`) and SQLite (offline development, tests) remain possible.

## Consequences

- The worker polls the queue. On Neon's free tier a longer `WORKER_POLL_INTERVAL_S` lets the compute idle.
- The VPS and the Neon project should be in the same region, because every request talks to the database.
