#!/bin/sh
# api:    migrate (Neon, idempotent) + bootstrap (also creates the CollegeApplier sample when SEED_SAMPLE=true),
#         check the agent registry, then serve
# worker: process jobs (the api container runs the migrations)
set -eu

case "${1:-api}" in
  api)
    python -m aentazo.cli migrate
    python -m aentazo.cli bootstrap
    # Registry check: prints problems (bad manifest, missing runner/contract/prompt) without blocking the API.
    python -m aentazo.cli doctor || echo "WARNING: agent registry problems (see above); fix before onboarding clients"
    exec uvicorn aentazo.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips='*' --log-level "${LOG_LEVEL:-info}"
    ;;
  worker)
    exec python -m aentazo.worker
    ;;
  migrate)
    exec python -m aentazo.cli migrate
    ;;
  *)
    exec "$@"
    ;;
esac
