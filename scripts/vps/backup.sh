#!/usr/bin/env bash
# Aentazo backup (second copy; Neon's point-in-time restore is the primary backup of the database).
#
#   1. pg_dump of the Neon database (DATABASE_URL_DIRECT, else DATABASE_URL) through a throwaway postgres client
#      container — nothing to install on the host, and the client matches Neon's Postgres version
#   2. uploaded images of every workspace (the `site` volume) and artifacts
#   3. keeps the newest $BACKUP_KEEP (default 14) of each, then copies offsite with rclone when BACKUP_RCLONE_REMOTE is set
#
#   sudo bash scripts/vps/backup.sh          # also run daily at 02:00 by infra/systemd/aentazo-backup.timer
#   bash scripts/vps/restore-check.sh        # prove the newest dump restores
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"
if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi

BACKUP_DIR="$ROOT/data/backups"
KEEP="${BACKUP_KEEP:-14}"
STAMP="$(date +%F-%H%M)"
PG_IMAGE="${PG_CLIENT_IMAGE:-postgres:17-alpine}"
COMPOSE="docker compose -f docker-compose.yml"
mkdir -p "$BACKUP_DIR"
log() { printf '%s [backup] %s\n' "$(date -u +%FT%TZ)" "$*"; }

# libpq URL from the app URL: drop the "+asyncpg" driver suffix; keep sslmode/channel_binding for Neon.
DB_URL="${DATABASE_URL_DIRECT:-${DATABASE_URL:-}}"
DB_URL="${DB_URL/postgresql+asyncpg:/postgresql:}"
DB_URL="${DB_URL/postgres+asyncpg:/postgresql:}"

# ── 1. Database ───────────────────────────────────────────────────────────
if [[ "$DB_URL" == postgres* ]]; then
  DUMP_FILE="$BACKUP_DIR/aentazo-$STAMP.dump.gz"
  log "dumping the database → $DUMP_FILE"
  # --network host so a local-db profile (127.0.0.1:5432 via the dev override) works too.
  docker run --rm --network host "$PG_IMAGE" pg_dump -Fc --no-owner "$DB_URL" | gzip > "$DUMP_FILE.partial"
  if [[ ! -s "$DUMP_FILE.partial" ]] || ! gzip -t "$DUMP_FILE.partial"; then
    rm -f "$DUMP_FILE.partial"
    log "ERROR: dump is empty or corrupt"
    exit 1
  fi
  mv "$DUMP_FILE.partial" "$DUMP_FILE"
  log "database dump ok ($(du -h "$DUMP_FILE" | cut -f1))"
else
  log "DATABASE_URL is not Postgres (SQLite?): database dump skipped"
fi

# ── 2. Uploaded images + artifacts (named volumes, read through the api container) ──
for vol in site artifacts; do
  FILE="$BACKUP_DIR/$vol-$STAMP.tar.gz"
  if $COMPOSE exec -T api sh -c "test -d /data/$vol" >/dev/null 2>&1; then
    $COMPOSE exec -T api tar -czf - -C /data "$vol" > "$FILE.partial" || true
    if gzip -t "$FILE.partial" 2>/dev/null; then
      mv "$FILE.partial" "$FILE"
      log "$vol archived → $FILE ($(du -h "$FILE" | cut -f1))"
    else
      rm -f "$FILE.partial"
      log "WARNING: $vol archive was empty or corrupt"
    fi
  fi
done

# ── 3. Retention ──────────────────────────────────────────────────────────
for pattern in 'aentazo-*.dump.gz' 'site-*.tar.gz' 'artifacts-*.tar.gz'; do
  # shellcheck disable=SC2012
  ls -1t "$BACKUP_DIR"/$pattern 2>/dev/null | tail -n +"$((KEEP + 1))" | xargs -r rm -f
done

# ── 4. Offsite (optional) ─────────────────────────────────────────────────
if [[ -n "${BACKUP_RCLONE_REMOTE:-}" ]]; then
  if command -v rclone >/dev/null 2>&1; then
    log "copying backups offsite → $BACKUP_RCLONE_REMOTE"
    rclone copy "$BACKUP_DIR" "$BACKUP_RCLONE_REMOTE" --include 'aentazo-*.dump.gz' --include 'site-*.tar.gz' --include 'artifacts-*.tar.gz'
  else
    log "WARNING: BACKUP_RCLONE_REMOTE is set but rclone is not installed; offsite copy skipped"
  fi
fi
log "done"
