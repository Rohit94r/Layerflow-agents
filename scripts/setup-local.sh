#!/usr/bin/env bash
# Aentazo — one-time local setup on macOS / Linux. Safe to re-run.  (Windows: scripts/setup-local.ps1)
#
#   bash scripts/setup-local.sh        or   pnpm setup:unix
#
# Checks Python 3.12+, Node 20+, pnpm, Ollama; pulls the three models; creates apps/api/.venv; creates apps/api/.env
# (asks for the Neon connection string and the admin login, generates the secrets); runs migrate, bootstrap and
# doctor; optionally creates the CollegeApplier sample; installs the dashboard. Then: pnpm dev
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
API="$ROOT/apps/api"
ENV_FILE="$API/.env"
VENV_PY="$API/.venv/bin/python"

say()  { printf '\n\033[1;36m==>\033[0m %s\n' "$*"; }
ok()   { printf '   \033[32mOK\033[0m  %s\n' "$*"; }
warn() { printf '   \033[33m!\033[0m   %s\n' "$*"; }
die()  { printf '\n\033[31mERROR:\033[0m %s\n' "$*" >&2; exit 1; }
has()  { command -v "$1" >/dev/null 2>&1; }

get_env() {  # value of KEY in apps/api/.env without quotes ("" when missing or empty)
  [[ -f "$ENV_FILE" ]] || { echo ""; return; }
  grep -E "^[[:space:]]*$1=" "$ENV_FILE" | tail -n 1 | cut -d= -f2- | sed -e "s/^['\"]//" -e "s/['\"]$//"
}
set_env() {  # set KEY=VALUE (adds the line when missing); VALUE written literally
  local key="$1" value="$2" tmp
  tmp="$(mktemp)"
  if grep -qE "^[[:space:]]*$key=" "$ENV_FILE"; then
    awk -v k="$key" -v v="$value" 'BEGIN{done=0} $0 ~ "^[[:space:]]*"k"=" && !done {print k"="v; done=1; next} {print}' "$ENV_FILE" > "$tmp"
  else
    cat "$ENV_FILE" > "$tmp"; printf '%s=%s\n' "$key" "$value" >> "$tmp"
  fi
  mv "$tmp" "$ENV_FILE"
}

# ------------------------------------------------------------------ 1. tools
say "Checking tools"
PY=""
for cand in python3.12 python3.13 python3 python; do
  if has "$cand" && "$cand" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)' 2>/dev/null; then PY="$cand"; break; fi
done
[[ -n "$PY" ]] || die "Python 3.12 or newer is required (https://www.python.org/downloads/)"
ok "Python $("$PY" -c 'import platform; print(platform.python_version())')"
has node || die "Node.js 20 or newer is required (https://nodejs.org/)"
[[ "$(node -v | sed 's/^v//' | cut -d. -f1)" -ge 20 ]] || die "Node.js 20 or newer is required (found $(node -v))"
ok "Node $(node -v)"
if ! has pnpm; then
  warn "pnpm not found: enabling it through corepack"
  corepack enable >/dev/null 2>&1 || true
  has pnpm || npm install -g pnpm
fi
ok "pnpm $(pnpm -v)"
has ollama || die "Ollama is required (https://ollama.com/download)"
ok "Ollama installed"

# ----------------------------------------------------------------- 2. models
say "Models (Ollama)"
ollama list >/dev/null 2>&1 || die "Ollama is not running: start it (ollama serve) and re-run this script"
LISTED="$(ollama list)"
for m in qwen2.5:3b-instruct qwen2.5:7b-instruct nomic-embed-text; do
  if grep -qF "$m" <<<"$LISTED"; then ok "$m already pulled"; else echo "   pulling $m…"; ollama pull "$m"; ok "$m pulled"; fi
done

# ------------------------------------------------------------------- 3. venv
say "API environment (apps/api/.venv)"
cd "$API"
[[ -x "$VENV_PY" ]] || { "$PY" -m venv .venv; ok "virtual environment created"; }
"$VENV_PY" -m pip install --upgrade pip --quiet
"$VENV_PY" -m pip install -e ".[dev]" --quiet
ok "API installed"

# -------------------------------------------------------------------- 4. .env
say "Settings (apps/api/.env)"
[[ -f "$ENV_FILE" ]] || { cp "$API/.env.example" "$ENV_FILE"; ok ".env created from .env.example"; }
if [[ -z "$(get_env DATABASE_URL)" ]]; then
  echo "   Paste your Neon POOLED connection string (Neon console → Connect → pooled connection)."
  echo "   Type 'sqlite' instead to use a local SQLite file without Neon."
  read -r -p "   DATABASE_URL: " DB
  if [[ "$DB" == "sqlite" ]]; then DB="sqlite+aiosqlite:///./aentazo.db"
  elif [[ "$DB" != postgres* ]]; then die "That does not look like a Neon connection string (postgresql://…)"; fi
  set_env DATABASE_URL "'$DB'"
  if [[ "$DB" == postgres* ]]; then
    read -r -p "   Neon DIRECT connection string for migrations (optional, Enter to skip): " DIRECT
    [[ -n "$DIRECT" ]] && set_env DATABASE_URL_DIRECT "'$DIRECT'"
  fi
  ok "database set"
else
  ok "DATABASE_URL already set"
fi
[[ -n "$(get_env ADMIN_EMAIL)" ]] || { read -r -p "   Admin email (your dashboard login): " EMAIL; set_env ADMIN_EMAIL "$EMAIL"; }
if [[ -z "$(get_env ADMIN_PASSWORD)" ]]; then
  while true; do
    read -r -s -p "   Admin password (10+ characters, no single quote): " PASS; echo
    [[ ${#PASS} -ge 10 && "$PASS" != *"'"* ]] && break
    warn "too short or contains a single quote; try again"
  done
  set_env ADMIN_PASSWORD "'$PASS'"
fi
[[ -n "$(get_env APP_SECRET_KEY)" ]] || { set_env APP_SECRET_KEY "$("$PY" -c 'import secrets; print(secrets.token_urlsafe(48))')"; ok "APP_SECRET_KEY generated"; }
[[ -n "$(get_env TOKEN_ENCRYPTION_KEY)" ]] || {
  set_env TOKEN_ENCRYPTION_KEY "$("$PY" -c 'import base64, os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())')"
  ok "TOKEN_ENCRYPTION_KEY generated"
}

# --------------------------------------------------------- 5. database + checks
say "Database migrations, bootstrap and agent registry check"
"$VENV_PY" -m aentazo.cli migrate || die "migrate failed (check DATABASE_URL / DATABASE_URL_DIRECT)"
ok "database schema up to date"
"$VENV_PY" -m aentazo.cli bootstrap
ok "home workspace + admin ready"
"$VENV_PY" -m aentazo.cli doctor || warn "the agent registry reported problems (see above); the app still starts"
read -r -p "   Create the CollegeApplier sample project (SEO Room + Lead Room, SAMPLE-labelled data)? [y/N] " ANSWER
if [[ "$ANSWER" == [Yy]* ]]; then "$VENV_PY" -m aentazo.cli seed-sample; ok "CollegeApplier created"; fi

# ---------------------------------------------------------------- 6. dashboard
say "Dashboard dependencies (pnpm install)"
cd "$ROOT" && pnpm install
ok "dashboard ready"

say "Done"
cat <<EOF

   Start everything:   pnpm dev
   Dashboard:          http://localhost:3000   (log in with ADMIN_EMAIL / ADMIN_PASSWORD from apps/api/.env)
   API health:         http://localhost:8000/api/v1/health
   Tests (offline):    cd apps/api && .venv/bin/python -m pytest
   Guide:              docs/setup/local-dev.md
EOF
