#!/usr/bin/env bash
# Rebuild and restart the stack after new code has been copied to this folder (run by the GitHub Actions deploy).
# Works for a dedicated VPS and for one behind a shared proxy (set SHARED_PROXY=1 in .env or the environment).
# Safe to run by hand:  bash scripts/vps/deploy.sh
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."

PROJECT="${COMPOSE_PROJECT:-layerflow-agents}"
FILES=(-f docker-compose.yml)
if [[ "${SHARED_PROXY:-}" == "1" ]] || grep -qs '^SHARED_PROXY=1' .env; then FILES+=(-f docker-compose.shared-proxy.yml); fi
C=(docker compose -p "$PROJECT" "${FILES[@]}")
SERVICES=(searxng api worker web)
grep -qs '^COMPOSE_PROFILES=.*local-db' .env && SERVICES=(postgres "${SERVICES[@]}")
grep -qs '^COMPOSE_PROFILES=.*local-model' .env && SERVICES=(ollama "${SERVICES[@]}")

echo "==> backup (best effort)"; bash scripts/vps/backup.sh >/dev/null 2>&1 || echo "   backup skipped"
echo "==> build"; "${C[@]}" build api web
echo "==> start (api runs migrations on boot)"; "${C[@]}" up -d --remove-orphans "${SERVICES[@]}"
for i in $(seq 1 60); do
  if "${C[@]}" exec -T api python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health',timeout=5)" >/dev/null 2>&1; then
    echo "==> healthy"; "${C[@]}" ps; docker image prune -f >/dev/null 2>&1 || true; exit 0
  fi
  sleep 3
done
echo "API not healthy after deploy: ${C[*]} logs --tail 200 api" >&2
exit 1
