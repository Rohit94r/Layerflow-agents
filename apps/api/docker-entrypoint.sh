#!/bin/sh
# api:    migrate + bootstrap (idempotent), check the agent registry, optionally seed the sample project, then serve
# worker: wait for migrations (the api runs them), then process jobs
set -eu

case "${1:-api}" in
  api)
    python -m app.cli migrate
    python -m app.cli bootstrap
    # Registry check: prints problems (bad manifest, missing runner/contract/prompt) without blocking the API.
    python -m app.cli doctor || echo "WARNING: agent registry problems (see above); fix before onboarding clients"
    if [ "${SEED_SAMPLE:-false}" = "true" ]; then
      python -m app.cli seed-sample || echo "WARNING: sample project not seeded"
    fi
    exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips='*' --log-level "${LOG_LEVEL:-info}"
    ;;
  worker)
    exec python -m app.worker
    ;;
  migrate)
    exec python -m app.cli migrate
    ;;
  *)
    exec "$@"
    ;;
esac
