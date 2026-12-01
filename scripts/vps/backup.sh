#!/usr/bin/env bash
# Aentazo VPS backup: database dump + artifacts (scripts/backup.sh, which also pushes offsite with rclone when
# BACKUP_RCLONE_REMOTE is set) plus the uploaded images of every workspace (the `site` volume).
#
#   sudo bash scripts/vps/backup.sh          # the systemd timer runs scripts/backup.sh daily at 02:00
#   bash scripts/restore_check.sh            # prove the newest dump restores
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

bash scripts/backup.sh

if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi
BACKUP_DIR="${BACKUP_DIR:-$ROOT/data/backups}"
case "$BACKUP_DIR" in /data/*) BACKUP_DIR="$ROOT/data/backups" ;; esac   # container path in .env → host path
KEEP="${BACKUP_KEEP:-14}"
STAMP="$(date +%F-%H%M)"
mkdir -p "$BACKUP_DIR"

SITE_FILE="$BACKUP_DIR/site-$STAMP.tar.gz"
if docker compose -f docker-compose.yml exec -T api sh -c 'test -d /data/site' >/dev/null 2>&1; then
  docker compose -f docker-compose.yml exec -T api tar -czf - -C /data site > "$SITE_FILE.partial"
  if gzip -t "$SITE_FILE.partial" 2>/dev/null; then
    mv "$SITE_FILE.partial" "$SITE_FILE"
    echo "site media archived → $SITE_FILE ($(du -h "$SITE_FILE" | cut -f1))"
  else
    rm -f "$SITE_FILE.partial"
    echo "WARNING: site media archive was empty or corrupt" >&2
  fi
fi

# Keep the newest $KEEP site archives.
ls -1t "$BACKUP_DIR"/site-*.tar.gz 2>/dev/null | tail -n +$((KEEP + 1)) | xargs -r rm -f

if [[ -n "${BACKUP_RCLONE_REMOTE:-}" ]] && command -v rclone >/dev/null; then
  rclone copy "$BACKUP_DIR" "$BACKUP_RCLONE_REMOTE" --include "site-*.tar.gz" --quiet && echo "site media copied offsite"
fi
