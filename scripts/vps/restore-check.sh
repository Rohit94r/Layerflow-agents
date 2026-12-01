#!/usr/bin/env bash
# Aentazo restore drill: restores the newest database dump into a THROWAWAY local Postgres container, checks that
# the core tables have rows, then removes the container. Your Neon database is never touched.
# (To test against Neon itself, create a Neon branch from the console instead: it is instant and free.)
#
#   bash scripts/vps/restore-check.sh [data/backups/aentazo-YYYY-MM-DD-HHMM.dump.gz]
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"
PG_IMAGE="${PG_CLIENT_IMAGE:-postgres:17-alpine}"
NAME="aentazo-restore-check"
log() { printf '%s [restore-check] %s\n' "$(date -u +%FT%TZ)" "$*"; }

DUMP_FILE="${1:-}"
if [[ -z "$DUMP_FILE" ]]; then
  # shellcheck disable=SC2012
  DUMP_FILE="$(ls -1t data/backups/aentazo-*.dump.gz 2>/dev/null | head -n 1 || true)"
fi
[[ -n "$DUMP_FILE" && -f "$DUMP_FILE" ]] || { log "ERROR: no dump found (run scripts/vps/backup.sh first)"; exit 1; }
gzip -t "$DUMP_FILE"
log "using $DUMP_FILE"

cleanup() { docker rm -f "$NAME" >/dev/null 2>&1 || true; }
trap cleanup EXIT
cleanup
docker run -d --name "$NAME" -e POSTGRES_PASSWORD=check -e POSTGRES_DB=restore "$PG_IMAGE" >/dev/null
for _ in $(seq 1 30); do
  docker exec "$NAME" pg_isready -U postgres -d restore >/dev/null 2>&1 && break
  sleep 1
done

log "restoring"
gunzip -c "$DUMP_FILE" | docker exec -i "$NAME" pg_restore -U postgres -d restore --no-owner --no-acl --exit-on-error

COUNTS="$(docker exec "$NAME" psql -v ON_ERROR_STOP=1 -U postgres -d restore -At -F ' ' -c "
  select 'tenants', count(*) from tenants
  union all select 'users', count(*) from users
  union all select 'agents', count(*) from agents
  union all select 'pipeline_runs', count(*) from pipeline_runs
  union all select 'dataset_records', count(*) from dataset_records;")"
printf '%s\n' "$COUNTS" | sed 's/^/    /'
TENANTS="$(printf '%s\n' "$COUNTS" | awk '$1=="tenants"{print $2}')"
if [[ -z "$TENANTS" || "$TENANTS" -lt 1 ]]; then
  log "ERROR: restored database has no workspaces — the backup is not usable"
  exit 1
fi
log "restore check PASSED"
