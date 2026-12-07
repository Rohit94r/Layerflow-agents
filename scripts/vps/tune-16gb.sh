#!/usr/bin/env bash
# LayerFlow — tune an existing install for a 4 vCPU / 16 GB VPS (e.g. Hostinger KVM 4).
#
#   cd /opt/layerflow && sudo bash scripts/vps/tune-16gb.sh          # 3B writer (fastest, safest)
#   cd /opt/layerflow && sudo bash scripts/vps/tune-16gb.sh --7b     # 7B writer (better prose, slower)
#
# Run this ONCE after scripts/vps/install.sh. It edits .env (with a timestamped backup),
# pulls the models, and recreates the containers with smaller memory caps.
# On an 8 vCPU / 32 GB box (KVM 8) do NOT run this — the defaults are already correct.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

WRITER="qwen2.5:3b-instruct"
MAX_MODELS=2
OLLAMA_CAP=10g
RESTART=1

for arg in "$@"; do
  case "$arg" in
    --7b)         WRITER="qwen2.5:7b-instruct"; MAX_MODELS=3; OLLAMA_CAP=12g ;;
    --no-restart) RESTART=0 ;;
    *) printf 'Unknown option: %s\nUsage: bash scripts/vps/tune-16gb.sh [--7b] [--no-restart]\n' "$arg" >&2; exit 2 ;;
  esac
done

[[ -f .env ]] || { echo "ERROR: .env not found — run scripts/vps/install.sh first." >&2; exit 1; }
command -v docker >/dev/null || { echo "ERROR: Docker not installed — run scripts/vps/install.sh first." >&2; exit 1; }

say() { printf '\n\033[1;34m==>\033[0m \033[1m%s\033[0m\n' "$*"; }
ok()  { printf '   \033[32m✓\033[0m %s\n' "$*"; }

# ---------------------------------------------------------------- .env --------
backup=".env.bak.$(date +%Y%m%d%H%M%S)"
cp -p .env "$backup"
ok "backed up .env to $backup"

# sed replacement values are simple here, but escape the metacharacters anyway.
set_env() {
  local key="$1" value="$2" escaped
  escaped=$(printf '%s' "$value" | sed -e 's/[\\|&]/\\&/g')
  if grep -q "^${key}=" .env; then
    sed -i "s|^${key}=.*|${key}=${escaped}|" .env
  else
    printf '\n%s=%s\n' "$key" "$value" >> .env
  fi
}

say "Writing the 16 GB profile into .env"
set_env MODEL_PROVIDER              ollama
set_env COMPOSE_PROFILES            local-model
set_env OLLAMA_BASE_URL             http://ollama:11434
set_env MODEL_FAST                  qwen2.5:3b-instruct
set_env MODEL_WRITER                "$WRITER"
set_env MODEL_EMBED                 nomic-embed-text
set_env MODEL_VISION                ""
set_env MODEL_CONCURRENCY           1
set_env MODEL_NUM_CTX               8192
set_env OLLAMA_MAX_LOADED_MODELS    "$MAX_MODELS"
set_env OLLAMA_NUM_PARALLEL         1
set_env OLLAMA_KEEP_ALIVE           24h
set_env OLLAMA_MEM_LIMIT            "$OLLAMA_CAP"
set_env POSTGRES_SHARED_BUFFERS     256MB
set_env POSTGRES_EFFECTIVE_CACHE_SIZE 1GB
set_env POSTGRES_MEM_LIMIT          1g
set_env API_MEM_LIMIT               768m
set_env WORKER_MEM_LIMIT            1536m
chmod 600 .env
ok "writer=$WRITER · ollama cap=$OLLAMA_CAP · loaded models=$MAX_MODELS"

if [[ $RESTART -eq 0 ]]; then
  ok "skipping restart (--no-restart). Run: bash scripts/vps/pull-models.sh && docker compose -f docker-compose.yml up -d"
  exit 0
fi

# ------------------------------------------------------------- models ----------
say "Pulling models named in .env"
bash scripts/vps/pull-models.sh

# ------------------------------------------------------------- restart ---------
say "Recreating containers with the new memory caps"
COMPOSE="docker compose -f docker-compose.yml"
$COMPOSE up -d --remove-orphans

say "Waiting for the API"
for i in $(seq 1 60); do
  if $COMPOSE exec -T api python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health',timeout=5)" >/dev/null 2>&1; then
    ok "API healthy"
    break
  fi
  sleep 5
  [[ $i -eq 60 ]] && { echo "API did not become healthy — check: $COMPOSE logs api" >&2; exit 1; }
done

ok "done. Verify: $COMPOSE ps && curl -s https://<your-domain>/api/v1/health"
echo
echo "Tip: keep the 8 GB swap file created by install.sh. If the box ever feels tight,"
echo "re-run this script without --7b, or upgrade to KVM 8 (no code changes needed)."
