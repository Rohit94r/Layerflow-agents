-- Aentazo — local Postgres initialisation (only for COMPOSE_PROFILES=local-db; Neon is the default database).
-- Runs once, when the `pgdata` volume is first created (docker-entrypoint-initdb.d).
-- The schema is managed by Alembic migrations (python -m aentazo.cli migrate), not here.
-- On Neon, pgcrypto is available by default; nothing else is required.
create extension if not exists pgcrypto;
