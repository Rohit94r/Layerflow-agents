#!/usr/bin/env bash
# Pull the models named in .env into the Ollama container, then warm the fast model so the first run is quick.
#   ./scripts/vps/pull-models.sh
# On a KVM 4 (16 GB) only the fast model and the embedder stay loaded; the 7B writer loads when a writing step
# runs and is freed after OLLAMA_KEEP_ALIVE (30m). That is expected, not an error.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"
# shellcheck disable=SC1091
set -a; source .env; set +a
COMPOSE="docker compose -f docker-compose.yml"

MODELS=("${MODEL_FAST:-qwen2.5:3b-instruct}" "${MODEL_WRITER:-qwen2.5:7b-instruct}" "${MODEL_EMBED:-nomic-embed-text}")
# Optional vision model for image alt text
[ -n "${MODEL_VISION:-}" ] && MODELS+=("$MODEL_VISION")

for m in "${MODELS[@]}"; do
  echo "==> pulling $m"
  $COMPOSE exec -T ollama ollama pull "$m"
done

echo "==> warming up the fast model"
$COMPOSE exec -T ollama ollama run "${MODEL_FAST:-qwen2.5:3b-instruct}" "Reply with OK." >/dev/null 2>&1 || true

$COMPOSE exec -T ollama ollama list
$COMPOSE exec -T ollama ollama ps
echo "Models ready. Check the agent registry: docker compose exec api python -m app.cli doctor"
echo "Measure real speed:                    docker compose exec api python /srv/layerflow/scripts/bench_model.py"
